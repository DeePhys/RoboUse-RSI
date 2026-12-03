from collections import OrderedDict
from types import SimpleNamespace

import numpy as np
from robocasa.wrappers.gym_wrapper import PandaOmronKeyConverter

from robouse_rsi.core.types import Observation

from .motion import Motion
from .simulation import CAM_ALIAS, RolloutTerminal, TargetSimulation


class World:
    def __init__(self, task, seed, episode, *, action_limit=None, scene_split="target"):
        if action_limit is not None and (type(action_limit) is not int or action_limit <= 0):
            raise ValueError("Expected a positive RoboCasa task horizon")
        self.action_limit = action_limit
        self.sim = TargetSimulation(task, scene_split, seed)
        self.ep = episode
        self.steps = 0
        # The reference environment client resets on connect; primitive setup resets again.
        self.sim.reset()
        self.raw = self.sim.reset()
        self.language = self.raw.get("language") or self.sim.get_task_language()
        if not self.language:
            raise ValueError("Missing native task language")
        self.motion = Motion(self)
        self.frames = {}
        self.scenes = OrderedDict()
        self.scene_index = -1
        self.criteria = self.sim.get_success_criteria_text()
        self.snapshot()

    @property
    def current_raw_obs(self):
        return self.raw

    @property
    def eef_pos(self):
        return np.asarray(self.raw["robot0_eef_pos"])

    @property
    def gripper_qpos(self):
        return np.asarray(self.raw["robot0_gripper_qpos"])

    def rgb(self, name):
        camera = CAM_ALIAS[name]
        if camera not in self.frames:
            self.frames[camera] = self.sim.render_camera(camera, 256, 256, False)[::-1].copy()
        return self.frames[camera]

    def observe(self):
        return Observation(
            instruction=self.language,
            step=self.steps,
            images={k: self.rgb(k) for k in ("agentview", "navview", "wrist")},
            robot_state={
                k: np.asarray(self.raw[k]).tolist()
                for k in (
                    "robot0_eef_pos",
                    "robot0_eef_quat",
                    "robot0_base_pos",
                    "robot0_base_quat",
                    "robot0_gripper_qpos",
                )
            },
        )

    def policy_obs(self):
        mapping = {
            "gripper_qpos": "gripper_qpos",
            "base_position": "base_pos",
            "base_rotation": "base_quat",
            "end_effector_position_relative": "base_to_eef_pos",
            "end_effector_rotation_relative": "base_to_eef_quat",
        }
        return {
            **{
                "state." + k: np.asarray(self.raw["robot0_" + v], np.float32)
                for k, v in mapping.items()
            },
            **{
                "video." + c: self.rgb(c)
                for c in (
                    "robot0_agentview_left",
                    "robot0_agentview_right",
                    "robot0_eye_in_hand",
                )
            },
        }

    @property
    def terminal(self):
        return self.success or (self.action_limit is not None and self.steps >= self.action_limit)

    def step(self, action):
        if self.action_limit is not None and self.terminal:
            raise RolloutTerminal()
        before = self.observe()
        self.raw, _, _, _ = self.sim.step(action)
        self.frames = {}
        self.steps += 1
        after = self.observe()
        self.ep.event(
            "benchmark",
            "robot.transition",
            data={
                "observation": before,
                "next_observation": after,
                "action": np.asarray(action).copy(),
                "fps": self.sim.env.control_freq,
                "action_schema": {
                    "shape": [12],
                    "representation": "PandaOmron native composite action",
                },
                "source": "benchmark_control_step",
            },
        )

        if self.action_limit is not None:
            self.success = self.sim.check_success()
            if self.terminal:
                raise RolloutTerminal()

    def snapshot(self):
        maps = {}
        for name in ("agentview", "wrist", "navview"):
            camera = CAM_ALIAS[name]
            rgb, depth = self.sim.render_camera(camera, 256, 256, True)
            self.frames[camera] = rgb[::-1].copy()
            depth = depth[::-1]
            rows, cols = np.indices(depth.shape)
            camera_points = np.stack(
                (cols * depth, rows * depth, depth, np.ones_like(depth)), axis=-1
            )
            transform = self.sim.get_camera_transform(camera, 256, 256)
            maps[name + "_world.npz"] = (camera_points @ transform.T)[..., :3].astype(np.float32)
        if self.action_limit is None or self.steps == 0:
            self.success = self.sim.check_success()
        self.progress = self.sim.get_task_progress()
        self.scene_index += 1
        self.scenes[self.scene_index] = SimpleNamespace(
            step_idx=self.scene_index,
            artifacts=maps,
            observation=self.observe(),
            feedback=self.state(),
        )
        if len(self.scenes) > 25:
            self.scenes.popitem(last=False)

    def state(self):
        return {
            "task_language": self.language,
            "task_progress": self.progress,
            "success": self.success,
            "vla_desync": self.motion._vla_desync,
            "step": self.scene_index,
            **(
                {"action_steps": self.steps, "action_limit": self.action_limit}
                if self.action_limit is not None
                else {}
            ),
        }

    def get(self, step):
        return self.scenes[self.scene_index if step == -1 else step]

    def load(self, name, *, step):
        return self.get(step).artifacts[name]

    def policy_action(self, actions, base_clip):
        if base_clip is not None:
            actions = {
                **actions,
                "action.base_motion": np.clip(actions["action.base_motion"], -base_clip, base_clip),
            }
        return self.sim.reassemble_env_action(PandaOmronKeyConverter.unmap_action(actions))
