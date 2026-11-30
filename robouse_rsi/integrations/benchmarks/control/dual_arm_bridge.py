"""Adapt the official RoboDojo EvalEnv to public, budgeted motion primitives."""

from dataclasses import asdict
from types import SimpleNamespace

from robouse_rsi.core.types import Action, ActionChunk
from robouse_rsi.integrations.benchmarks.control import dual_arm_primitives
from robouse_rsi.integrations.benchmarks.control.position_ik import _solve_ik_position


class DualArmPrimitiveBridge:
    operations = (
        "view_env_state",
        "back_project",
        "move_to",
        "set_gripper",
        "stabilize",
        "place_in_bin",
    )

    def __init__(self, environment, codec):
        self.environment, self.codec = environment, codec
        self.records = []
        self.primitives = SimpleNamespace(
            env=self, _last_obs=None, _check_cancelled=self.check_budget
        )

    def reset_records(self):
        self.records = [self.codec.observe(self.environment)]
        self.primitives._last_obs = None

    def check_budget(self):
        if self.codec.episode_done(self.environment):
            raise RuntimeError("Environment is terminal; motion is unavailable")

    def get_obs(self):
        return self.environment.get_obs()

    def solve_ik_position(self, arm, xyz):
        return _solve_ik_position(self.environment, arm, xyz)

    def step(self, action):
        self.check_budget()
        receipt = self.codec.execute(
            self.environment, ActionChunk((Action("robot", "native", action),))
        )
        if receipt.executed != 1:
            raise RuntimeError("Native action was rejected")
        return (
            self.get_obs(),
            0.0,
            False,
            {
                "status": {
                    "step": int(self.environment.take_action_cnt[0]),
                    "step_limit": int(self.environment.step_lim),
                }
            },
        )

    def call(self, operation, arguments):
        if operation not in self.operations:
            raise ValueError("Unknown public primitive")
        if operation == "view_env_state":
            if not self.records:
                self.reset_records()
            index = arguments.get("step", -1)
            observation = (
                self.codec.observe(self.environment) if index == -1 else self.records[index]
            )
            return {"observation": asdict(observation), "recorded_states": len(self.records)}
        # Policy calls can move the robot between primitive invocations. Never
        # back-project pixels against an observation cached before that motion.
        self.primitives._last_obs = self.get_obs()
        result = getattr(dual_arm_primitives, operation)(self.primitives, None, **arguments)
        if operation not in ("back_project",):
            self.records.append(self.codec.observe(self.environment))
        return dict(result.data)
