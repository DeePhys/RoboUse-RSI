"""Load unchanged TOOL definitions and execute the public robo protocol."""

import importlib.util
import sys
from pathlib import Path

import numpy as np

from robouse_rsi.config.shell_profiles import base_task, profile, verify_source
from robouse_rsi.execution.tools.shell_protocol import base_commands, parse_command
from robouse_rsi.robotics.motion.shell_motion import geometry, motion
from robouse_rsi.robotics.motion.shell_motion.core import BadRequest, tool_rotation
from robouse_rsi.utils.serialization import plain


class Registry:
    def __init__(self, root, task="fold_clothes"):
        self.root = Path(root) if root is not None else None
        self.source = verify_source(self.root)
        self._task_imports = None
        execution_root = self.root
        if self.source.get("task_pack"):
            from robouse_rsi.integrations.hexashell.task_pack import TaskPackImports

            self._task_imports = TaskPackImports(self.root)
            execution_root = self._task_imports.root
            self.source["import_adapter"] = self._task_imports.provenance()
        self.commands = {}
        self.descriptors = base_commands()
        manuals = [
            (self.root / "interface/INTERFACE.md").read_text()
            if self.root is not None
            else (Path(__file__).parents[2] / "config/prompts/shell_interface.md").read_text()
        ]
        for resources in profile(execution_root, task):
            directory = resources
            module_name = f"_robouse_rsi_tool_{base_task(task)}_{directory.name}"
            spec = importlib.util.spec_from_file_location(module_name, directory / "tool.py")
            module = importlib.util.module_from_spec(spec)
            sys.modules[module_name] = module
            spec.loader.exec_module(module)
            manuals.append((resources / "interface.md").read_text())
            for command in module.TOOL["commands"]:
                name = command["name"]
                if name in self.descriptors:
                    raise ValueError(f"Duplicate shell command: {name}")
                self.descriptors[name] = command
                self.commands[name] = (module, command)
        self.manual = manuals[0] + "\n\n# Extra tools for this task\n\n" + "\n\n".join(manuals[1:])
        self.last_result = {}

    def close(self):
        if self._task_imports is not None:
            self._task_imports.close()

    def execute(self, api, argv):
        if isinstance(argv, list) and argv and argv[0] == "robo":
            argv = argv[1:]
        if api.over:
            return {"episode_over": True, "step": api.step}, 3
        if argv == ["--help"]:
            return {"commands": sorted(self.descriptors), "manual": self.manual}, 0
        try:
            name, args = parse_command(argv, self.descriptors)
            if any(isinstance(v, float) and not np.isfinite(v) for v in args.values()):
                raise BadRequest("All numeric arguments must be finite")
            if api.over:
                return {"episode_over": True, "step": api.step}, 3
            budget = name not in ("obs", "status", "done")
            if name in self.commands:
                budget = self.commands[name][1].get("budget", False)
            before = api.step
            if budget:
                api.commands_used += 1
            if name in self.commands:
                api.read_only = not budget
                try:
                    result = self.commands[name][0].run(api, name, args)
                finally:
                    api.read_only = False
                result, code = result if isinstance(result, tuple) else (result, 0)
            elif name == "status":
                return dict(
                    self.last_result,
                    step=api.step,
                    budget_left=60 - api.commands_used,
                    episode_over=api.over,
                ), 0
            elif name == "obs":
                api._cached_obs = None
                result, code = {"plan_ok": True}, 0
            elif name == "done":
                api.stop("done")
                result, code = {"plan_ok": True}, 0
            elif name == "wait":
                if args["sec"] < 0:
                    raise BadRequest("wait must be nonnegative")
                seconds = min(5.0, args["sec"])
                alive = api.hold(int(np.ceil(seconds * motion.CONTROL_HZ)))
                result, code = (
                    {"plan_ok": True, "clipped": seconds != args["sec"]},
                    0 if alive else 3,
                )
            elif name == "home":
                tags = ["left", "right"] if args["arm"] == "both" else [args["arm"]]
                seqs = {
                    tag: motion.time_path(
                        np.stack([api.arm(tag).joints(), api.arm(tag).home_joints]),
                        settings=api.motion_settings,
                    )
                    for tag in tags
                    if np.max(np.abs(api.arm(tag).joints() - api.arm(tag).home_joints))
                    > api.motion_settings.settle_tolerance
                }
                alive = api.run(seqs)
                for _ in range(api.motion_settings.settle_max_steps):
                    if not alive or all(
                        np.max(np.abs(api.arm(tag).joints() - api.arm(tag).home_joints))
                        <= api.motion_settings.settle_tolerance
                        for tag in tags
                    ):
                        break
                    alive = api.hold(1)
                result, code = {"plan_ok": True}, 0 if alive else 3
            else:
                arm = api.arm(args["arm"])
                result = {}
                if name == "gripper":
                    value = {"open": 1.0, "close": 0.0}.get(args["value"])
                    if value is None:
                        value = float(args["value"])
                    code = 0 if api.set_gripper(arm, value) else 3
                    result.update(plan_ok=True, gripper=arm.gripper())
                else:
                    target = arm.tcp().copy()
                    if name == "move":
                        delta = np.array([args[f"d{x}"] for x in "xyz"])
                        target[:3, 3] += np.clip(delta, -0.2, 0.2)
                    elif name == "point":
                        target[:3, :3] = tool_rotation(args["preset"], args["open"], target[:3, :3])
                    else:
                        rotation = geometry.rotation_from_rpy_deg(
                            *[np.clip(args[x], -90, 90) for x in ("roll", "pitch", "yaw")]
                        )
                        target[:3, :3] = (
                            rotation @ target[:3, :3]
                            if args["frame"] == "world"
                            else target[:3, :3] @ rotation
                        )
                    code = api.move_tcp(arm, target, result)
                    if name == "move":
                        result["clipped"] = bool(np.any(np.abs(delta) > 0.2))
                    elif name == "rotate":
                        result["clipped"] = any(abs(args[x]) > 90 for x in ("roll", "pitch", "yaw"))
            if api.commands_used >= 60 and not api.over:
                api.stop("command_budget")
            result = plain(
                dict(
                    result,
                    requested=dict(command=name, **args),
                    action_steps=api.step - before,
                    step=api.step,
                    sim_time_s=api.step / motion.CONTROL_HZ,
                    sim_time_left_s=api.sim_time_left(),
                    budget_left=60 - api.commands_used,
                    episode_over=api.over,
                )
            )
            self.last_result = result
            return result, code
        except (BadRequest, ValueError) as exc:
            # Argument rejection before physics is free. A tool that already
            # dispatched motion must retain both the command charge and evidence.
            moved = "before" in locals() and api.step != before
            if "budget" in locals() and budget and not moved:
                api.commands_used -= 1
            if api.commands_used >= 60 and not api.over:
                api.stop("command_budget")
            return {
                "plan_ok": False,
                "plan_fail_reason": "execution_error" if moved else "invalid_arguments",
                "plan_detail": str(exc),
                "action_steps": api.step - before if "before" in locals() else 0,
                "step": api.step,
                "budget_left": 60 - api.commands_used,
                "episode_over": api.over,
            }, 2 if moved else 1
