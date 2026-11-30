"""Own a single task in the pinned RLinf LIBERO-PRO benchmark wrapper."""

import os
from pathlib import Path

import numpy as np


def cpu(value):
    if hasattr(value, "detach"):
        return value.detach().cpu().numpy()
    if isinstance(value, dict):
        return {k: cpu(v) for k, v in value.items()}
    if isinstance(value, (tuple, list)):
        return [cpu(v) for v in value]
    return value


class LiberoEnvironment:
    def __init__(
        self,
        *,
        suite="libero_object_swap",
        task=2,
        seed=0,
        max_steps=10000,
        control_freq=20,
        config_root="data/libero-config",
    ):
        if not isinstance(task, int) or task < 0 or not isinstance(seed, int) or seed < 0:
            raise ValueError("Task and seed must be nonnegative integers")
        if max_steps < 1:
            raise ValueError("max_steps must be positive")
        if (
            type(control_freq) not in (int, float)
            or not np.isfinite(control_freq)
            or control_freq <= 0
        ):
            raise ValueError("control_freq must be finite and positive")
        # Explicit native constructor input, also used for control-step timestamps.
        self.control_freq = float(control_freq)
        os.environ["LIBERO_TYPE"] = "pro"
        os.environ.setdefault("MUJOCO_GL", "egl")
        os.environ.setdefault("PYOPENGL_PLATFORM", "egl")
        base = Path(config_root).resolve()
        base.mkdir(parents=True, exist_ok=True)
        path = base / "pro"
        path.mkdir(exist_ok=True)
        os.environ["LIBERO_CONFIG_PATH"] = str(path)
        from omegaconf import OmegaConf
        from rlinf.envs.sim.libero.libero_env import LiberoEnv
        from rlinf.envs.sim.libero.utils import benchmark

        instance = benchmark.get_benchmark(suite)()
        if task >= instance.n_tasks:
            raise ValueError("Task is outside suite")
        trials = len(instance.get_task_init_states(task))
        if not trials:
            raise ValueError("Task has no initial states")
        reset_id = sum(len(instance.get_task_init_states(t)) for t in range(task)) + seed % trials
        self.identity = {
            "benchmark": "libero_pro",
            "suite": suite,
            "task": task,
            "seed": seed,
            "reset_id": reset_id,
        }
        self.max_steps = max_steps
        cfg = OmegaConf.create(
            {
                "env_type": "libero",
                "task_suite_name": suite,
                "auto_reset": False,
                "ignore_terminations": False,
                "max_steps_per_rollout_epoch": max_steps,
                "max_episode_steps": max_steps,
                "use_rel_reward": False,
                "use_step_penalty": False,
                "reward_coef": 1.0,
                "reset_gripper_open": True,
                "is_eval": True,
                "seed": seed,
                "group_size": 1,
                "use_fixed_reset_state_ids": True,
                "use_ordered_reset_state_ids": True,
                "specific_reset_id": reset_id,
                "video_cfg": {
                    "save_video": False,
                    "info_on_video": False,
                    "video_base_dir": str(base / "videos"),
                },
                "init_params": {
                    "camera_heights": 256,
                    "camera_widths": 256,
                    "camera_depths": True,
                    "horizon": max_steps,
                    "control_freq": self.control_freq,
                },
            }
        )
        self.native = LiberoEnv(
            cfg=cfg, num_envs=1, seed_offset=0, total_num_processes=1, worker_info=None
        )
        self.observation = None
        self.frames = []
        self.steps = 0
        self.terminated = self.truncated = False
        self._views = {}

    def _strip(self, obs):
        return {k: cpu(v)[0] if v is not None else None for k, v in obs.items()}

    def reset(self, **options):
        if options:
            raise ValueError("LIBERO task/seed are fixed at construction")
        obs, _ = self.native.reset()
        self.observation = self._strip(obs)
        self.steps = 0
        self.terminated = self.truncated = False
        self.frames = []
        self._views = {}
        self.initial_observation = self.observation
        return self.observation

    def step(self, action):
        if self.terminated or self.truncated:
            raise RuntimeError("Cannot act after terminal state")
        value = np.asarray(action, dtype=np.float32)
        if value.shape != (7,) or not np.isfinite(value).all():
            raise ValueError("Expected seven finite OSC action values")
        obs, reward, term, trunc, info = self.native.step(value[None])
        self.observation = self._strip(obs)
        self.steps += 1
        self._views = {}
        self.terminated = bool(np.asarray(cpu(term)).any())
        self.truncated = bool(np.asarray(cpu(trunc)).any()) or self.steps >= self.max_steps
        from robouse_rsi.core.recording import record_evidence

        record_evidence(
            "benchmark",
            "control_step.executed",
            step=self.steps,
            action=value,
            state={k: v for k, v in self.observation.items() if "image" not in k},
            terminated=self.terminated,
            truncated=self.truncated,
        )
        self.frames.append(
            {
                "step": self.steps,
                "action": value.copy(),
                "observation": self.observation,
                "terminated": self.terminated,
                "truncated": self.truncated,
            }
        )
        return self.observation, cpu(reward), self.terminated, self.truncated, cpu(info)

    def raw_obs(self):
        return cpu(self.native.current_raw_obs[0])

    def camera(self, name):
        if name not in ("agentview", "wrist"):
            raise ValueError("Unknown camera")
        if name not in self._views:
            source = "agentview" if name == "agentview" else "robot0_eye_in_hand"
            rgb, depth = self.native.render_camera(
                camera_name=source, height=1024, width=1024, depth=True
            )
            meta = self.native.get_camera_meta(camera_name=source, height=1024, width=1024)
            self._views[name] = (
                np.ascontiguousarray(cpu(rgb)[::-1]),
                np.ascontiguousarray(cpu(depth)[::-1]),
                cpu(meta),
            )
        return self._views[name]

    def close(self):
        if self.native is not None:
            self.native.env.close()
            self.native = None
