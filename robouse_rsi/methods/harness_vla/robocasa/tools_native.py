import inspect
from pathlib import Path
from typing import get_type_hints

import jsonschema
import numpy as np
from pydantic import create_model

from robouse_rsi.core.decisions import Capability, ToolOutcome
from robouse_rsi.execution.tools.capabilities import CapabilityRegistry

from .geometry import back_project_batch, query_world_map
from .simulation import RolloutTerminal

MOTION = (
    "navigate_to",
    "move_base",
    "move_to",
    "move_delta",
    "rotate_pitch",
    "set_gripper",
    "release",
    "scripted_grasp",
)


class NativeTools(CapabilityRegistry):
    def resolve(self, call):
        try:
            return super().resolve(call)
        except jsonschema.ValidationError as error:
            message = error.message
            spec = next(s for s in self.specifications() if s.name == call.name)
            return spec, lambda args, context: ToolOutcome(
                "error", 0, {"invalid_arguments": message}
            )


class KitchenTools:
    def __init__(
        self,
        world,
        policy,
        task,
        out,
        memory_root: Path,
        *,
        policy_window=None,
        policy_max_chunks=None,
    ):
        # Target50 uses 40 eight-step chunks. An explicit window alone requests one chunk.
        if policy_max_chunks is None:
            policy_max_chunks = 40 if policy_window is None else 1
        if policy_window is None:
            policy_window = 8
        if type(policy_window) is not int or policy_window < 1:
            raise ValueError("policy_window must be a positive integer")
        if type(policy_max_chunks) is not int or policy_max_chunks < 1:
            raise ValueError("policy_max_chunks must be a positive integer")
        self.policy_max_chunks = policy_max_chunks
        self.policy_window = policy_window
        self.world = world
        self.policy = policy
        self.reads = []
        self.infra = None
        self.audit_name = f"{task}_{world.sim.split}_s{world.sim.seed}.json"
        self.output = out / "agent-output"
        self.output.mkdir()
        names = [
            "global/GLOBAL_MEMORY.md",
            f"task-specific/{task}_s0.json",
            f"task-specific/{task}_s0_recipe.jsonl",
        ]
        optional = f"task-specific/{task}.md"
        if (memory_root / optional).is_file():
            names.append(optional)
        self.memory = {n: (memory_root / n).read_text() for n in names}

    def read_text_file(self, path: str, max_chars: int = 40000):
        """Read a listed same-task or global memory, the success criteria, or this run's audit."""
        source = self.memory.get(path)
        if path == "success_criteria.md":
            source = self.world.criteria
        if path == self.audit_name and (self.output / path).is_file():
            source = (self.output / path).read_text()
        if source is None:
            return {"error": "File outside this run's selected files"}
        self.reads.append(path)
        return {"path": path, "content": source[: max(0, min(max_chars, 100000))]}

    def list_dir(self, path: str = ""):
        """List files available in this run."""
        paths = [*self.memory, "success_criteria.md", self.audit_name]
        return {"files": [n for n in paths if n.startswith(path.removeprefix("./"))]}

    def write_text_file(self, path: str, content: str):
        """Save the audit in this run's output directory."""
        if path != self.audit_name:
            return {"error": "Use the declared output audit filename"}
        (self.output / path).write_text(content)
        return {"path": path}

    def view_env_state(self, step: int | None = None):
        """Read state and camera images from the latest or a saved command index."""
        try:
            scene = self.world.get(-1 if step is None else step)
        except KeyError:
            return {"error": "Step unavailable"}
        return {**scene.feedback, "observation": scene.observation}

    def delegate(self, prompt: str, base_clip: float | None, force_reset: bool):
        w = self.world
        if base_clip is not None and (not np.isfinite(base_clip) or base_clip < 0):
            return {"error": "base_clip must be finite and nonnegative"}
        if force_reset or w.motion._vla_desync:
            self.policy.reset()
        w.motion._vla_desync = False
        initial = w.steps
        contact = False
        obj = None
        start_xy = w.raw["robot0_base_pos"][:2].copy()
        low_z = float(w.eef_pos[2])
        peak_lift = 0.0
        for _ in range(self.policy_max_chunks):
            for _ in range(self.policy_window):
                actions = self.policy.act(w.policy_obs(), w.language)
                try:
                    w.step(w.policy_action(actions, base_clip))
                except RolloutTerminal:
                    break
            grasped, name = w.sim.grasp_contact()
            if grasped:
                contact, obj = True, name or obj
            finished = w.terminal if w.action_limit is not None else w.sim.check_success()
            if finished:
                break
            low_z = min(low_z, float(w.eef_pos[2]))
            peak_lift = max(peak_lift, float(w.eef_pos[2]) - low_z)
        success = w.success if w.action_limit is not None else w.sim.check_success()
        status = "action_limit" if w.terminal else "cap"
        grip = float(w.gripper_qpos[0])
        held = float(actions["action.gripper_close"][0]) >= 0.5 and 0.004 < grip < 0.039
        return {
            "ok": True,
            "status": "success" if success else status,
            "steps_applied": w.steps - initial,
            "prompt": w.language,
            "chunks": (w.steps - initial + self.policy_window - 1) // self.policy_window,
            "effective_prompt": w.language,
            "requested_prompt": prompt,
            "prompt_overridden": prompt != w.language,
            "effective_max_chunks": self.policy_max_chunks,
            "effective_n_action_steps": self.policy_window,
            "effective_settle_patience": 999,
            "base_clip": base_clip,
            "grasp_detected": contact or held,
            "grasp_obj": obj,
            "grasped": grasped or held,
            "grasp_contact": grasped,
            "held_apart": held,
            "gripper_qpos": round(grip, 3),
            "peak_lift": round(peak_lift, 3),
            "base_drift": round(float(np.linalg.norm(w.raw["robot0_base_pos"][:2] - start_xy)), 3),
        }

    def openwam_skill(self, prompt: str, base_clip: float | None = None, force_reset: bool = False):
        """Full-body OpenWAM skill. Pass the full live task language verbatim."""
        return self.delegate(prompt, base_clip, force_reset)

    def openwam_arm(self, prompt: str, base_clip: float | None = 0.1, force_reset: bool = False):
        """OpenWAM arm skill with base velocities clamped to 0.1 by default."""
        return self.delegate(prompt, base_clip, force_reset)

    def registry(self):
        registry = NativeTools()
        w = self.world

        def register(fn, effect, *, geometry=False):
            signature = inspect.signature(fn)
            hints = get_type_hints(fn, include_extras=True)
            fields = {
                name: (
                    hints[name],
                    ... if parameter.default == parameter.empty else parameter.default,
                )
                for name, parameter in signature.parameters.items()
                if name != "state"
            }
            schema = create_model(fn.__name__ + "Args", **fields).model_json_schema()
            schema["additionalProperties"] = False

            def invoke(args, context):
                start = w.steps

                def perform():
                    try:
                        return fn(**args, state=w) if geometry else fn(**args)
                    except RolloutTerminal:
                        return {"terminal": True, "steps_applied": w.steps - start}

                try:
                    if effect == "motion":
                        w.motion._vla_desync = True
                    if effect == "policy":
                        value = w.ep.call(
                            "policy",
                            fn.__name__,
                            perform,
                            {**args, "effective_prompt": w.language},
                        )
                    else:
                        value = perform()
                    data = value.data if hasattr(value, "data") else value
                    if effect in ("motion", "policy"):
                        w.snapshot()
                        data = {
                            "tool_result": data,
                            **w.state(),
                            "observation": w.observe(),
                        }
                    return ToolOutcome("completed", w.steps - start, data)
                except Exception as exc:
                    self.infra = exc
                    raise

            registry.register(
                Capability(fn.__name__, inspect.getdoc(fn) or fn.__name__, schema, effect),
                invoke,
            )

        for fn in (
            self.read_text_file,
            self.list_dir,
            self.write_text_file,
            self.view_env_state,
        ):
            register(fn, "read")
        for fn in (back_project_batch, query_world_map):
            register(fn, "read", geometry=True)
        for name in MOTION:
            register(getattr(w.motion, name), "motion")
        for fn in (self.openwam_skill, self.openwam_arm):
            register(fn, "policy")
        return registry
