"""Single-episode bridge to native observation and bounded repair primitives."""

from __future__ import annotations

from robouse_rsi.config.control.supervision import REPAIR_LIMITS
from robouse_rsi.core.errors import PrimitiveExecutionError
from robouse_rsi.core.types import Action, ActionChunk, Observation
from robouse_rsi.integrations.benchmarks.codecs.robodojo import RoboDojoCodec
from robouse_rsi.orchestration.recovery.execution.robodojo import RoboDojoExecutionMixin
from robouse_rsi.utils.image.arrays import ensure_chw_uint8
from robouse_rsi.utils.serialization import plain


class RoboDojoSupervision(RoboDojoExecutionMixin):
    def __init__(self, environment):
        self.env = environment
        self._act_log = []
        self._init_intervention_state()

    def _require_env(self):
        return self.env

    def _observation(self):
        return self.env.get_obs()

    def observe(self):
        raw = self._observation()
        state = {
            k: plain(v)
            for k, v in raw["state"].items()
            if k
            in (
                "left_arm_joint_state",
                "right_arm_joint_state",
                "left_ee_joint_state",
                "right_ee_joint_state",
                "left_ee_pose",
                "right_ee_pose",
            )
        }
        cameras = {
            "overview": "cam_head",
            "left_hand": "cam_left_wrist",
            "right_hand": "cam_right_wrist",
        }
        images = {
            cameras[name]: ensure_chw_uint8(value).transpose(1, 2, 0).copy()
            for name, value in RoboDojoCodec().observation(raw).images.items()
        }
        return Observation(
            str(raw.get("instruction", "")), int(self.env.take_action_cnt[0]), images, state
        )

    def _sim_action(self, action):
        # Repairs spend real simulator actions and the same episode step budget.
        if self.env.is_episode_end():
            raise PrimitiveExecutionError(
                "Episode ended before repair action", reason="episode_end"
            )
        if self._intervene_steps >= self._repair_step_limit:
            raise PrimitiveExecutionError("Repair control-step budget exhausted", reason="budget")
        from robouse_rsi.core.recording import current_sink

        def execute():
            return RoboDojoCodec().execute(
                self.env, ActionChunk((Action("robot", "native_command", dict(action)),))
            )

        sink = current_sink()
        receipt = (
            sink.call("benchmark", "execute", execute, dict(action), role="environment")
            if sink
            else execute()
        )
        self._intervene_steps += receipt.executed
        if receipt.executed != 1:
            raise PrimitiveExecutionError("Repair command was not executed", reason="episode_end")
        from robouse_rsi.core.recording import record_evidence

        record_evidence(
            "benchmark",
            "control_step.executed",
            action=dict(action),
            step=int(self.env.take_action_cnt[0]),
            source="intervention",
        )

    def begin_repair(
        self, primitive_budget=REPAIR_LIMITS.max_primitives, step_budget=REPAIR_LIMITS.step_budget
    ):
        self._round_budget, self._round_used = primitive_budget, 0
        self._intervene_steps = 0
        self._repair_step_limit = step_budget
        self._cartesian_blocked = False
        self._window_faults = 0

    def execute_plan(self, plan):
        # Deliberately limited public primitives; no snapshot rewind or oracle.
        results = []
        for item in plan:
            op, arm, grip = item["op"], item["arm"], item["gripper"]
            try:
                if op == "nudge":
                    out = self.nudge(item["delta"], arm=arm, gripper=grip)
                elif op == "rotate":
                    out = self.rotate(item["delta"], arm=arm, gripper=grip)
                elif op == "gripper":
                    out = self.gripper(grip, arm=arm)
                else:
                    raise ValueError("Unsupported repair primitive")
            except PrimitiveExecutionError as exc:
                out = {"ok": False, "reason": exc.reason, "message": str(exc)}
            results.append({"primitive": item, "feedback": out})
            if (
                not out.get("ok")
                or out.get("closed_empty")
                or out.get("overshoot")
                or self.env.is_episode_end()
            ):
                break
        return {
            "steps": self._intervene_steps,
            "executed": results,
            "ok": len(results) == len(plan) and all(x["feedback"].get("ok") for x in results),
        }

    def stop(self):
        # Ask the benchmark to finalize the present state, not a model-reported score.
        self.env.step_lim = int(self.env.take_action_cnt[0])
        self.env.is_episode_end()

    def result(self):
        return {
            "success": bool(self.env.success[0]) if self.env.end_flag[0] else None,
            "steps": int(self.env.take_action_cnt[0]),
            "terminal": bool(self.env.end_flag[0]),
        }
