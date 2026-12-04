from __future__ import annotations

import ast
import importlib
import os
import pickle
from collections.abc import Sequence
from importlib.util import find_spec
from pathlib import Path
from typing import Any

CONTROLLER_CONFIGS_PATH = Path(
    "cosmos_policy/experiments/robot/robocasa/robocasa_controller_configs.pkl"
)

TASK_MAX_STEPS = {
    "PnPCounterToCab": 500,
    "PnPCabToCounter": 500,
    "PnPCounterToSink": 700,
    "PnPSinkToCounter": 500,
    "PnPCounterToMicrowave": 600,
    "PnPMicrowaveToCounter": 500,
    "PnPCounterToStove": 500,
    "PnPStoveToCounter": 500,
    "OpenSingleDoor": 500,
    "CloseSingleDoor": 500,
    "OpenDoubleDoor": 1000,
    "CloseDoubleDoor": 700,
    "OpenDrawer": 500,
    "CloseDrawer": 500,
    "TurnOnStove": 500,
    "TurnOffStove": 500,
    "TurnOnSinkFaucet": 500,
    "TurnOffSinkFaucet": 500,
    "TurnSinkSpout": 500,
    "CoffeeSetupMug": 600,
    "CoffeeServeMug": 600,
    "CoffeePressButton": 300,
    "TurnOnMicrowave": 500,
    "TurnOffMicrowave": 500,
}

TEST_LAYOUT_STYLE_PAIRS = {(1, 1), (2, 2), (4, 4), (6, 9), (7, 10)}


def recovery_controller_path() -> Path:
    """Locate the controller in a Cosmos checkout or its installed Python package."""
    source = os.environ.get("COSMOS_POLICY_SRC")
    if source:
        return Path(source).expanduser() / CONTROLLER_CONFIGS_PATH
    root = os.environ.get("COSMOS_POLICY_ROOT")
    if root:
        return Path(root).expanduser() / "src/cosmos-policy" / CONTROLLER_CONFIGS_PATH
    package = find_spec("cosmos_policy")
    if package and package.submodule_search_locations:
        for directory in package.submodule_search_locations:
            candidate = Path(directory) / CONTROLLER_CONFIGS_PATH.relative_to("cosmos_policy")
            if candidate.is_file():
                return candidate
    if CONTROLLER_CONFIGS_PATH.is_file():
        return CONTROLLER_CONFIGS_PATH.resolve()
    raise FileNotFoundError(
        "RoboCasa recovery requires the Cosmos controller configuration. "
        "Set COSMOS_POLICY_SRC to the cosmos-policy checkout."
    )


def create_native_environment(**settings):
    importlib.import_module("robocasa")  # Registers the native tasks with robosuite.
    return importlib.import_module("robosuite").make(**settings)


def training_layout_style_pairs(
    excluded_layouts: Sequence[int] = (),
) -> tuple[tuple[int, int], ...]:
    """Return every RoboCasa scene except the five official test scenes."""
    excluded = {int(layout) for layout in excluded_layouts}
    return tuple(
        (layout, style)
        for layout in range(10)
        for style in range(12)
        if layout not in excluded
        if (layout, style) not in TEST_LAYOUT_STYLE_PAIRS
    )


def create_robocasa_env(
    cfg: Any,
    *,
    seed: int | None,
    episode_idx: int,
) -> Any:
    """Create an environment with the exact official RoboCasa arguments."""
    try:
        import robocasa  # noqa: F401 - importing registers RoboCasa environments
        import robosuite  # noqa: F401 - validate the native runtime dependency
    except ImportError as exc:
        raise RuntimeError(
            "RoboCasa evaluation requires the pinned RoboCasa and robosuite packages"
        ) from exc

    if cfg.layout_and_style_ids == "TRAIN_NONTEST":
        from robosuite.environments.base import REGISTERED_ENVS

        env_class = REGISTERED_ENVS[cfg.task_name]
        all_layout_style_ids = training_layout_style_pairs(
            getattr(env_class, "EXCLUDE_LAYOUTS", ())
        )
    else:
        all_layout_style_ids = (
            ast.literal_eval(cfg.layout_and_style_ids) if cfg.layout_and_style_ids else None
        )
    if all_layout_style_ids:
        scene_index = (cfg.seed + episode_idx) % len(all_layout_style_ids)
        layout_and_style_ids = (all_layout_style_ids[scene_index],)
    else:
        layout_and_style_ids = None

    try:
        with cfg.controller_configs_path.open("rb") as stream:
            controller_configs = pickle.load(stream)
    except OSError as exc:
        raise RuntimeError(
            f"cannot load official RoboCasa controller config: {cfg.controller_configs_path}"
        ) from exc

    from robouse_rsi.integrations.benchmarks.loading import create_environment

    return create_environment(
        "robocasa",
        env_name=cfg.task_name,
        robots=cfg.robots,
        controller_configs=controller_configs,
        camera_names=["robot0_agentview_left", "robot0_agentview_right", "robot0_eye_in_hand"],
        camera_widths=cfg.env_img_res,
        camera_heights=cfg.env_img_res,
        has_renderer=False,
        has_offscreen_renderer=True,
        ignore_done=True,
        use_object_obs=True,
        use_camera_obs=True,
        camera_depths=False,
        seed=seed,
        obj_instance_split=cfg.obj_instance_split,
        generative_textures=None,
        randomize_cameras=cfg.randomize_cameras,
        layout_and_style_ids=layout_and_style_ids,
        translucent_robot=False,
    )
