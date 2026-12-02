"""Collect RoboCasa rollouts with arm observations and per-query task-state labels."""

from __future__ import annotations

import os
from collections import deque
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any, TextIO

import numpy as np

from robouse_rsi.evaluation.runners.robocasa_batch import (
    EpisodeArtifacts,
    EpisodeResult,
    InferenceClient,
    RemoteEvalConfig,
    _request_id,
    _target_object_eef_distance,
    _write_query_record,
    run_batch,
    run_batch_from_options,
)
from robouse_rsi.evaluation.runners.robocasa_batch import (
    validate_config as validate_config,
)
from robouse_rsi.integrations.benchmarks.codecs.robocasa import (
    arm_to_environment_action,
)
from robouse_rsi.integrations.benchmarks.observations.robocasa import (
    _grasped_object_names,
)
from robouse_rsi.integrations.benchmarks.observations.robocasa import (
    prepare_arm_observation as prepare_observation,
)
from robouse_rsi.integrations.benchmarks.robocasa_factory import (
    CONTROLLER_CONFIGS_PATH as CONTROLLER_CONFIGS_PATH,
)
from robouse_rsi.integrations.benchmarks.robocasa_factory import (
    TASK_MAX_STEPS,
    create_robocasa_env,
)
from robouse_rsi.integrations.transport.inference.validation import (
    validate_single_response as _validate_single_response,
)
from robouse_rsi.utils.arrays import copy_arrays as _copy_observation
from robouse_rsi.utils.io.json import atomic_write_json as _atomic_write_json


@dataclass
class PendingQuery:
    """Track a prediction, grasp state, and task progress at successive rollout checkpoints."""

    query_index: int
    request_id: str
    timestep: int
    selected_seed: int
    selected_value: float
    pre_observation: dict[str, np.ndarray]
    imagined_observation: dict[str, np.ndarray]
    planned_actions: np.ndarray
    grasped_0: list[str]
    task_success_0: bool
    task_state_0: dict[str, Any]
    task_description: str
    min_target_object_eef_distance: float
    min_gripper_aperture: float
    max_gripper_aperture: float
    min_target_object_eef_distance_t0_t8: float
    min_gripper_aperture_t0_t8: float
    max_gripper_aperture_t0_t8: float
    min_target_object_eef_distance_t0_t16: float
    min_gripper_aperture_t0_t16: float
    max_gripper_aperture_t0_t16: float
    actual_8: dict[str, np.ndarray] | None = None
    grasped_8: list[str] | None = None
    task_success_8: bool | None = None
    task_state_8: dict[str, Any] | None = None
    actual_16: dict[str, np.ndarray] | None = None
    grasped_16: list[str] | None = None
    task_success_16: bool | None = None
    task_state_16: dict[str, Any] | None = None


def _gripper_aperture(observation: Mapping[str, np.ndarray]) -> float:
    return float(
        np.linalg.norm(np.asarray(observation["proprio"], dtype=np.float64)[:2])
    )


def _finite_or_none(value: float) -> float | None:
    """Keep strict JSON while marking task-inapplicable privileged metrics."""
    numeric = float(value)
    return numeric if np.isfinite(numeric) else None


def _task_success(env: Any) -> bool:
    """Collection-only task state; never included in verifier inputs."""
    return bool(env._check_success())


def _json_scalar(value: Any) -> bool | float | int | str | None:
    if isinstance(value, (bool, np.bool_)):
        return bool(value)
    if isinstance(value, (int, np.integer)):
        return int(value)
    if isinstance(value, (float, np.floating)):
        return _finite_or_none(float(value))
    if isinstance(value, str):
        return value
    return None


def _task_state(env: Any, task_name: str) -> dict[str, Any]:
    """Capture minimal privileged mechanism state for offline labeling only."""
    family = "pnp"
    raw: Mapping[str, Any] = {}
    if "Door" in task_name:
        family = "door"
        raw = env.door_fxtr.get_door_state(env=env)
    elif "Drawer" in task_name:
        family = "drawer"
        raw = env.drawer.get_door_state(env=env)
    elif task_name in {"TurnOnSinkFaucet", "TurnOffSinkFaucet", "TurnSinkSpout"}:
        family = "sink"
        raw = env.sink.get_handle_state(env=env)
    elif task_name in {"TurnOnStove", "TurnOffStove"}:
        family = "stove"
        raw = env.stove.get_knobs_state(env=env)
    elif task_name == "CoffeePressButton":
        family = "button"
        raw = env.coffee_machine.get_state()
    elif task_name in {"TurnOnMicrowave", "TurnOffMicrowave"}:
        family = "button"
        raw = env.microwave.get_state()
    state = {str(key): _json_scalar(value) for key, value in raw.items()}
    context: dict[str, Any] = {}
    if family == "stove":
        context["target_knob"] = _json_scalar(getattr(env, "knob", None))
    return {"family": family, "values": state, "context": context}


def _save_query_sample(
    sample_root: Path,
    cfg: RemoteEvalConfig,
    episode_idx: int,
    pending: PendingQuery,
    actual_32: Mapping[str, np.ndarray],
    grasped_0: list[str],
    grasped_32: list[str],
    task_success_32: bool,
    task_state_32: Mapping[str, Any],
    executed_actions: list[np.ndarray],
    *,
    layout_id: int | None,
    style_id: int | None,
) -> None:
    if (
        pending.actual_8 is None
        or pending.grasped_8 is None
        or pending.task_success_8 is None
        or pending.task_state_8 is None
        or pending.actual_16 is None
        or pending.grasped_16 is None
        or pending.task_success_16 is None
        or pending.task_state_16 is None
    ):
        return
    episode_root = sample_root / f"episode_{episode_idx:04d}"
    episode_root.mkdir(parents=True, exist_ok=True)
    stem = f"query_{pending.query_index:05d}_t{pending.timestep:04d}"
    array_path = episode_root / f"{stem}.npz"
    metadata_path = episode_root / f"{stem}.json"
    actual_32_copy = _copy_observation(actual_32)
    action_stop = min(len(executed_actions), pending.timestep + cfg.chunk_size)
    actual_actions = np.asarray(
        executed_actions[pending.timestep : action_stop], dtype=np.float64
    )
    arrays = {
        "pre_primary": pending.pre_observation["primary_image"],
        "pre_secondary": pending.pre_observation["secondary_image"],
        "pre_wrist": pending.pre_observation["wrist_image"],
        "pre_proprio": pending.pre_observation["proprio"],
        "imagined_primary_t32": pending.imagined_observation["future_image"],
        "imagined_secondary_t32": pending.imagined_observation["future_image2"],
        "imagined_wrist_t32": pending.imagined_observation["future_wrist_image"],
        "actual_primary_t8": pending.actual_8["primary_image"],
        "actual_secondary_t8": pending.actual_8["secondary_image"],
        "actual_wrist_t8": pending.actual_8["wrist_image"],
        "actual_proprio_t8": pending.actual_8["proprio"],
        "actual_primary_t16": pending.actual_16["primary_image"],
        "actual_secondary_t16": pending.actual_16["secondary_image"],
        "actual_wrist_t16": pending.actual_16["wrist_image"],
        "actual_proprio_t16": pending.actual_16["proprio"],
        "actual_primary_t32": actual_32_copy["primary_image"],
        "actual_secondary_t32": actual_32_copy["secondary_image"],
        "actual_wrist_t32": actual_32_copy["wrist_image"],
        "actual_proprio_t32": actual_32_copy["proprio"],
        "planned_actions_t0_t32": np.asarray(pending.planned_actions, dtype=np.float64),
        "executed_actions_t0_t32": actual_actions,
    }
    temporary = array_path.with_suffix(".npz.tmp")
    with temporary.open("wb") as stream:
        np.savez_compressed(stream, **arrays)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temporary, array_path)
    gripper = pending.planned_actions[:, -1]
    metadata = {
        "schema": "cosmos_rethink_query/v1",
        "array_file": array_path.name,
        "episode_index": episode_idx,
        "query_index": pending.query_index,
        "request_id": pending.request_id,
        "query_timestep": pending.timestep,
        "selected_seed": pending.selected_seed,
        "selected_value": pending.selected_value,
        "task_name": cfg.task_name,
        "task_description": pending.task_description,
        "environment_seed": (cfg.seed + episode_idx) * 256,
        "obj_instance_split": cfg.obj_instance_split,
        "layout_id": layout_id,
        "style_id": style_id,
        "imagined_horizon_actions": cfg.chunk_size,
        "first_actual_horizon_actions": cfg.num_open_loop_steps,
        "actual_actions_recorded": int(actual_actions.shape[0]),
        "planned_gripper_min": float(np.min(gripper)),
        "planned_gripper_max": float(np.max(gripper)),
        "grasped_objects_t0": grasped_0,
        "grasped_objects_t8": pending.grasped_8,
        "grasped_objects_t16": pending.grasped_16,
        "grasped_objects_t32": grasped_32,
        "any_grasp_t0": bool(grasped_0),
        "any_grasp_t8": bool(pending.grasped_8),
        "any_grasp_t16": bool(pending.grasped_16),
        "any_grasp_t32": bool(grasped_32),
        "target_grasp_t0": "obj" in grasped_0,
        "target_grasp_t8": "obj" in pending.grasped_8,
        "target_grasp_t16": "obj" in pending.grasped_16,
        "target_grasp_t32": "obj" in grasped_32,
        "task_success_t0": pending.task_success_0,
        "task_success_t8": pending.task_success_8,
        "task_success_t16": pending.task_success_16,
        "task_success_t32": task_success_32,
        "task_state_t0": pending.task_state_0,
        "task_state_t8": pending.task_state_8,
        "task_state_t16": pending.task_state_16,
        "task_state_t32": dict(task_state_32),
        "min_target_object_eef_distance_t0_t8": _finite_or_none(
            pending.min_target_object_eef_distance_t0_t8
        ),
        "min_gripper_aperture_t0_t8": pending.min_gripper_aperture_t0_t8,
        "max_gripper_aperture_t0_t8": pending.max_gripper_aperture_t0_t8,
        "min_target_object_eef_distance_t0_t16": _finite_or_none(
            pending.min_target_object_eef_distance_t0_t16
        ),
        "min_gripper_aperture_t0_t16": pending.min_gripper_aperture_t0_t16,
        "max_gripper_aperture_t0_t16": pending.max_gripper_aperture_t0_t16,
        "min_target_object_eef_distance_t0_t32": _finite_or_none(
            pending.min_target_object_eef_distance
        ),
        "min_gripper_aperture_t0_t32": pending.min_gripper_aperture,
        "max_gripper_aperture_t0_t32": pending.max_gripper_aperture,
    }
    _atomic_write_json(metadata_path, metadata)


def run_episode(
    cfg: RemoteEvalConfig,
    env: Any,
    task_description: str,
    client: InferenceClient,
    episode_idx: int,
    query_log: TextIO,
    log_file: TextIO,
) -> EpisodeArtifacts:
    """Run one already-reset episode using an episode-local action queue."""
    obs = None
    for _ in range(10):
        dummy_action = np.zeros(env.action_spec[0].shape)
        obs, _, _, _ = env.step(dummy_action)
    if obs is None:
        raise RuntimeError("RoboCasa stabilization produced no observation")

    action_queue: deque[np.ndarray] = deque()
    pending_queries: list[PendingQuery] = []
    executed_actions: list[np.ndarray] = []
    sample_root = cfg.output_dir / "rethink_samples" / cfg.task_name / cfg.run_id
    primary_images: list[np.ndarray] = []
    secondary_images: list[np.ndarray] = []
    wrist_images: list[np.ndarray] = []
    future_predictions: list[dict[str, np.ndarray]] = []
    success = False
    episode_length = 0
    query_count = 0

    for timestep in range(TASK_MAX_STEPS[cfg.task_name]):
        observation = prepare_observation(obs, cfg.flip_images)
        primary_images.append(observation["primary_image"])
        secondary_images.append(observation["secondary_image"])
        wrist_images.append(observation["wrist_image"])

        grasped_now = _grasped_object_names(env)
        task_success_now = _task_success(env)
        task_state_now = _task_state(env, cfg.task_name)
        target_object_eef_distance = _target_object_eef_distance(env, observation)
        gripper_aperture = _gripper_aperture(observation)
        for pending in list(pending_queries):
            pending.min_target_object_eef_distance = min(
                pending.min_target_object_eef_distance, target_object_eef_distance
            )
            pending.min_gripper_aperture = min(
                pending.min_gripper_aperture, gripper_aperture
            )
            pending.max_gripper_aperture = max(
                pending.max_gripper_aperture, gripper_aperture
            )
            elapsed = timestep - pending.timestep
            if elapsed <= 8:
                pending.min_target_object_eef_distance_t0_t8 = min(
                    pending.min_target_object_eef_distance_t0_t8,
                    target_object_eef_distance,
                )
                pending.min_gripper_aperture_t0_t8 = min(
                    pending.min_gripper_aperture_t0_t8, gripper_aperture
                )
                pending.max_gripper_aperture_t0_t8 = max(
                    pending.max_gripper_aperture_t0_t8, gripper_aperture
                )
            if elapsed <= cfg.num_open_loop_steps:
                pending.min_target_object_eef_distance_t0_t16 = min(
                    pending.min_target_object_eef_distance_t0_t16,
                    target_object_eef_distance,
                )
                pending.min_gripper_aperture_t0_t16 = min(
                    pending.min_gripper_aperture_t0_t16, gripper_aperture
                )
                pending.max_gripper_aperture_t0_t16 = max(
                    pending.max_gripper_aperture_t0_t16, gripper_aperture
                )
            if elapsed == 8:
                pending.actual_8 = _copy_observation(observation)
                pending.grasped_8 = list(grasped_now)
                pending.task_success_8 = task_success_now
                pending.task_state_8 = task_state_now
            if elapsed == cfg.num_open_loop_steps:
                pending.actual_16 = _copy_observation(observation)
                pending.grasped_16 = list(grasped_now)
                pending.task_success_16 = task_success_now
                pending.task_state_16 = task_state_now
            if elapsed == cfg.chunk_size:
                _save_query_sample(
                    sample_root,
                    cfg,
                    episode_idx,
                    pending,
                    observation,
                    pending.grasped_0,
                    grasped_now,
                    task_success_now,
                    task_state_now,
                    executed_actions,
                    layout_id=getattr(env, "layout_id", None),
                    style_id=getattr(env, "style_id", None),
                )
                pending_queries.remove(pending)

        if not action_queue:
            request_id = _request_id(cfg.run_id, episode_idx, timestep)
            query_seed = cfg.seed + query_count * cfg.query_seed_stride
            response = client.infer(
                observation,
                task_description,
                seed=query_seed,
                num_queries=cfg.num_queries_best_of_n,
                num_denoising_steps_action=cfg.num_denoising_steps_action,
                return_future_images=cfg.request_future_images,
                request_id=request_id,
            )
            seeds, actions, values, selected_index, selected_future = (
                _validate_single_response(
                    response,
                    request_id=request_id,
                    base_seed=query_seed,
                    num_queries=cfg.num_queries_best_of_n,
                    chunk_size=cfg.chunk_size,
                    require_future_images=cfg.request_future_images,
                )
            )
            selected_actions = actions[selected_index, : cfg.num_open_loop_steps]
            action_queue.extend(
                selected_actions[index] for index in range(len(selected_actions))
            )
            if selected_future:
                future_predictions.append(selected_future)
                pending_queries.append(
                    PendingQuery(
                        query_index=query_count,
                        request_id=request_id,
                        timestep=timestep,
                        selected_seed=int(seeds[selected_index]),
                        selected_value=float(values[selected_index]),
                        pre_observation=_copy_observation(observation),
                        imagined_observation=_copy_observation(selected_future),
                        planned_actions=np.array(actions[selected_index], copy=True),
                        grasped_0=list(grasped_now),
                        task_success_0=task_success_now,
                        task_state_0=task_state_now,
                        task_description=task_description,
                        min_target_object_eef_distance=target_object_eef_distance,
                        min_gripper_aperture=gripper_aperture,
                        max_gripper_aperture=gripper_aperture,
                        min_target_object_eef_distance_t0_t8=target_object_eef_distance,
                        min_gripper_aperture_t0_t8=gripper_aperture,
                        max_gripper_aperture_t0_t8=gripper_aperture,
                        min_target_object_eef_distance_t0_t16=target_object_eef_distance,
                        min_gripper_aperture_t0_t16=gripper_aperture,
                        max_gripper_aperture_t0_t16=gripper_aperture,
                    )
                )
            _write_query_record(
                query_log,
                {
                    "episode_index": episode_idx,
                    "request_id": request_id,
                    "returned_seeds": [int(value) for value in seeds],
                    "selected_index": selected_index,
                    "selected_seed": int(seeds[selected_index]),
                    "timestep": timestep,
                    "values": [float(value) for value in values],
                    "value_dtype": str(values.dtype),
                    "action_dtype": str(actions.dtype),
                },
            )
            log_file.write(
                f"t={timestep}: selected seed {int(seeds[selected_index])} "
                f"with value {values[selected_index]!r}\n"
            )
            log_file.flush()
            query_count += 1

        policy_action = np.asarray(action_queue.popleft(), dtype=np.float64)
        executed_actions.append(np.array(policy_action, copy=True))
        action = arm_to_environment_action(policy_action, int(env.action_dim))
        obs, _, _, _ = env.step(action)
        episode_length += 1
        if env._check_success():
            success = True
            log_file.write(f"Success detected at timestep {timestep}\n")
            log_file.flush()
            break

    return EpisodeArtifacts(
        result=EpisodeResult(
            episode_index=episode_idx,
            task_description=task_description,
            success=success,
            episode_length=episode_length,
            environment_seed=(cfg.seed + episode_idx) * 256,
            query_count=query_count,
        ),
        primary_images=primary_images,
        secondary_images=secondary_images,
        wrist_images=wrist_images,
        future_predictions=future_predictions,
    )


def run_evaluation(
    cfg: RemoteEvalConfig,
    *,
    client: InferenceClient,
    env_factory: Callable[..., Any] = create_robocasa_env,
    video_saver: Callable[..., Any] | None = None,
    future_video_saver: Callable[..., Any] | None = None,
) -> dict[str, Any]:
    """Collect per-query task state alongside observed and predicted views for each episode."""
    return run_batch(
        cfg,
        run_episode=run_episode,
        client=client,
        env_factory=env_factory,
        video_saver=video_saver,
        future_video_saver=future_video_saver,
    )


def run_from_options(args) -> int:
    """Run the task-state collector from parsed CLI options."""
    return run_batch_from_options(args, run_evaluation)
