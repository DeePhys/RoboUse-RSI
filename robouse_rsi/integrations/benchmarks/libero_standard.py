"""Standard LIBERO through the common benchmark lifecycle and recording codec.

Adapted from the source branch's bounded LIBERO adapter; no method implementation
or learned knowledge is imported from an external project.
"""

from pathlib import Path

import numpy as np

from robouse_rsi.core.types import Observation
from robouse_rsi.integrations.benchmarks.codecs.libero import LiberoCodec


class StandardLiberoEnvironment:
    def __init__(
        self,
        *,
        suite="libero_spatial",
        task=0,
        seed=0,
        max_steps=300,
        resolution=256,
        config_root="data/libero-config/standard",
    ):
        if any(type(x) is not int or x < 0 for x in (task, seed)):
            raise ValueError("Task and seed must be nonnegative integers")
        if type(max_steps) is not int or max_steps < 1:
            raise ValueError("max_steps must be positive")
        if type(resolution) is not int or resolution < 32:
            raise ValueError("resolution must be at least 32")
        import os

        import yaml

        from robouse_rsi.integrations.benchmarks.loading import benchmark_root

        root = benchmark_root("libero")
        directory = Path(config_root).resolve()
        directory.mkdir(parents=True, exist_ok=True)
        paths = root / "libero/libero"
        (directory / "config.yaml").write_text(
            yaml.safe_dump(
                {
                    "benchmark_root": str(paths),
                    "bddl_files": str(paths / "bddl_files"),
                    "init_states": str(paths / "init_files"),
                    "datasets": str(root / "datasets"),
                    "assets": str(paths / "assets"),
                }
            ),
            encoding="utf-8",
        )
        os.environ["LIBERO_CONFIG_PATH"] = str(directory)
        from libero.libero import benchmark
        from libero.libero.envs import OffScreenRenderEnv

        suites = benchmark.get_benchmark_dict()
        if suite not in suites:
            raise ValueError(f"Unknown LIBERO suite: {suite}")
        instance = suites[suite]()
        if task >= instance.n_tasks:
            raise ValueError("Task is outside suite")
        description = instance.get_task(task)
        self.instruction = description.language
        self.task_file = str(
            paths / "bddl_files" / description.problem_folder / description.bddl_file
        )
        self.seed, self.max_steps = seed, max_steps
        self.identity = {"benchmark": "libero", "suite": suite, "task": task, "seed": seed}
        self.native = OffScreenRenderEnv(
            bddl_file_name=self.task_file,
            camera_heights=resolution,
            camera_widths=resolution,
            horizon=max_steps,
        )
        self.control_freq = getattr(self.native.env, "control_freq", None)
        self.observation = None
        self.steps = 0
        self.terminated = self.truncated = False

    def reset(self, **options):
        if options:
            raise ValueError("LIBERO task/seed are fixed at construction")
        self.native.seed(self.seed)
        self.observation = self.native.reset()
        self.steps = 0
        self.terminated = bool(self.native.check_success())
        self.truncated = False

    def step(self, action):
        if self.terminated or self.truncated:
            raise RuntimeError("Cannot act after terminal state")
        value = np.asarray(action, dtype=float)
        if value.shape != (7,) or not np.isfinite(value).all() or (abs(value) > 1).any():
            raise ValueError("LIBERO OSC requires seven finite values in [-1, 1]")
        self.observation, reward, done, info = self.native.step(value)
        self.steps += 1
        self.terminated = bool(self.native.check_success())
        self.truncated = bool(done) and not self.terminated or self.steps >= self.max_steps
        return self.observation, reward, self.terminated, self.truncated, info

    def close(self):
        if self.native is not None:
            self.native.close()
            self.native = None


class StandardLiberoCodec(LiberoCodec):
    def observe(self, env):
        raw = env.observation
        if raw is None:
            raise RuntimeError("Reset before observing")
        return Observation(
            env.instruction,
            env.steps,
            images={
                "overview": np.ascontiguousarray(raw["agentview_image"][::-1]),
                "wrist": np.ascontiguousarray(raw["robot0_eye_in_hand_image"][::-1]),
            },
            robot_state={
                key.removeprefix("robot0_"): raw[key]
                for key in (
                    "robot0_eef_pos",
                    "robot0_eef_quat",
                    "robot0_gripper_qpos",
                    "robot0_joint_pos",
                )
                if key in raw
            },
            episode_step_limit=env.max_steps,
        )

    def action_schema(self, env):
        return {**super().action_schema(env), "interface": "LIBERO OSC_POSE"}
