"""Read native RoboTwin scene settings without a policy-framework dependency."""

import importlib
from pathlib import Path

import yaml

from robouse_rsi.config.paths import benchmark_root


def create_environment(*, task_name, **options):
    if options:
        raise ValueError("RoboTwin constructor takes task_name; pass scene settings to reset")
    if not isinstance(task_name, str) or not task_name.isidentifier():
        raise ValueError("Invalid RoboTwin task name")
    return getattr(importlib.import_module(f"envs.{task_name}"), task_name)()


def reset_options(task_name, task_config="demo_clean", *, seed=0, episode=0):
    root = benchmark_root("robotwin")
    if not task_name.isidentifier() or not task_config.isidentifier():
        raise ValueError("Invalid RoboTwin task or configuration name")
    configs = root / "env_cfg/task_config"

    def read(path):
        with Path(path).open(encoding="utf-8") as stream:
            return yaml.safe_load(stream)

    options = read(configs / f"{task_config}.yml")
    embodiments = read(configs / "_embodiment_config.yml")
    cameras = read(configs / "_camera_config.yml")
    selected = options["embodiment"]
    if len(selected) not in (1, 3):
        raise ValueError("RoboTwin embodiment must contain one or three entries")
    left, right = selected[0], selected[0] if len(selected) == 1 else selected[1]
    for side, name in (("left", left), ("right", right)):
        robot = (root / embodiments[name]["file_path"]).resolve()
        options[f"{side}_robot_file"] = str(robot)
        options[f"{side}_embodiment_config"] = read(robot / "config.yml")
    options["dual_arm_embodied"] = len(selected) == 1
    if len(selected) == 3:
        options["embodiment_dis"] = selected[2]
    camera = cameras[options["camera"]["head_camera_type"]]
    options.update(
        task_name=task_name,
        task_config=task_config,
        head_camera_h=camera["h"],
        head_camera_w=camera["w"],
        seed=seed,
        now_ep_num=episode,
        is_test=True,
        eval_mode=True,
        save_data=False,
        render_freq=0,
    )
    return options
