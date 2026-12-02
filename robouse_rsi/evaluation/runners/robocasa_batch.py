"""Shared batch lifecycle and result format for sequential RoboCasa rollouts."""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Callable, Mapping
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Protocol, TextIO

import numpy as np

from robouse_rsi.integrations.benchmarks.robocasa_factory import (
    CONTROLLER_CONFIGS_PATH,
    TASK_MAX_STEPS,
    create_robocasa_env,
)
from robouse_rsi.integrations.transport.inference.client import CosmosPolicyClient
from robouse_rsi.utils.io.json import atomic_write_json
from robouse_rsi.utils.random import seed_everywhere


class InferenceClient(Protocol):
    """Predict a policy response from camera observations and a task instruction."""

    def infer(
        self,
        observation: Mapping[str, np.ndarray],
        task_description: str,
        **kwargs: Any,
    ) -> Any:
        """Return the policy response for the current observation and instruction."""
        ...


@dataclass(frozen=True)
class RemoteEvalConfig:
    """Configure the scene, query horizon, executed prefix, and output of a rollout batch."""

    task_name: str
    seed: int
    num_trials_per_task: int
    server_url: str
    output_dir: Path
    run_id: str
    num_queries_best_of_n: int = 1
    query_seed_stride: int = 0
    chunk_size: int = 32
    num_open_loop_steps: int = 16
    num_denoising_steps_action: int = 5
    request_future_images: bool = False
    flip_images: bool = True
    env_img_res: int = 224
    robots: str = "PandaMobile"
    controllers: str = "OSC_POSE"
    obj_instance_split: str = "A"
    layout_and_style_ids: str = "TRAIN_NONTEST"
    randomize_cameras: bool = False
    controller_configs_path: Path = CONTROLLER_CONFIGS_PATH


@dataclass
class EpisodeResult:
    """Record the native verdict, executed episode length, seed, and policy query count."""

    episode_index: int
    task_description: str
    success: bool
    episode_length: int
    environment_seed: int
    query_count: int


@dataclass
class EpisodeArtifacts:
    """Pair an episode result with camera frames and optional predicted views for video export."""

    result: EpisodeResult
    primary_images: list[np.ndarray]
    secondary_images: list[np.ndarray]
    wrist_images: list[np.ndarray]
    future_predictions: list[dict[str, np.ndarray]]


def validate_config(cfg: RemoteEvalConfig) -> None:
    """Validate the task, action horizons, and constraints of the remote inference protocol."""
    if cfg.task_name not in TASK_MAX_STEPS:
        raise ValueError(f"unsupported official RoboCasa task: {cfg.task_name!r}")
    if cfg.num_trials_per_task < 1:
        raise ValueError("num_trials_per_task must be positive")
    if cfg.query_seed_stride < 0:
        raise ValueError("query_seed_stride must be non-negative")
    if cfg.num_queries_best_of_n != 1:
        raise ValueError("sequential Rethink collection requires num_queries=1")
    if cfg.chunk_size < 1:
        raise ValueError("chunk_size must be positive")
    if not 1 <= cfg.num_open_loop_steps <= cfg.chunk_size:
        raise ValueError("num_open_loop_steps must be between 1 and chunk_size")
    if cfg.env_img_res != 224:
        raise ValueError("the current RPC protocol requires env_img_res=224")
    if not cfg.run_id or len(_request_id(cfg.run_id, 0, 0)) > 128:
        raise ValueError("run_id is empty or too long for auditable RPC request IDs")


def _target_object_eef_distance(
    env: Any, observation: Mapping[str, np.ndarray]
) -> float:
    body_ids = getattr(env, "obj_body_id", {})
    if not isinstance(body_ids, Mapping) or "obj" not in body_ids:
        return float("inf")
    eef_position = np.asarray(observation["proprio"], dtype=np.float64)[2:5]
    try:
        object_position = np.asarray(
            env.sim.data.body_xpos[int(body_ids["obj"])], dtype=np.float64
        )
    except (AttributeError, IndexError, TypeError, ValueError):
        return float("inf")
    return float(np.linalg.norm(object_position - eef_position))


def _request_id(run_id: str, episode_idx: int, timestep: int) -> str:
    return f"run-{run_id}/episode-{episode_idx:03d}/timestep-{timestep:04d}"


def _write_query_record(stream: TextIO, record: Mapping[str, Any]) -> None:
    stream.write(json.dumps(dict(record), sort_keys=True, allow_nan=False) + "\n")
    stream.flush()


def _save_episode_videos(
    cfg: RemoteEvalConfig,
    artifacts: EpisodeArtifacts,
    rollout_dir: Path,
    log_file: TextIO,
    video_saver: Callable[..., Any],
    future_video_saver: Callable[..., Any],
) -> None:
    result = artifacts.result
    video_saver(
        artifacts.primary_images,
        artifacts.secondary_images,
        artifacts.wrist_images,
        result.episode_index,
        success=result.success,
        task_description=result.task_description,
        rollout_data_dir=str(rollout_dir),
        log_file=log_file,
    )
    if not artifacts.future_predictions:
        return
    future_video_saver(
        artifacts.primary_images,
        artifacts.secondary_images,
        artifacts.wrist_images,
        result.episode_index,
        success=result.success,
        task_description=result.task_description,
        rollout_data_dir=str(rollout_dir),
        chunk_size=cfg.chunk_size,
        num_open_loop_steps=cfg.num_open_loop_steps,
        future_primary_image_predictions=[
            item["future_image"] for item in artifacts.future_predictions
        ],
        future_secondary_image_predictions=[
            item["future_image2"] for item in artifacts.future_predictions
        ],
        future_wrist_image_predictions=[
            item["future_wrist_image"] for item in artifacts.future_predictions
        ],
        show_diff=False,
        log_file=log_file,
        show_timestep=True,
    )


def run_batch(
    cfg: RemoteEvalConfig,
    *,
    run_episode: Callable[
        [RemoteEvalConfig, Any, str, InferenceClient, int, TextIO, TextIO],
        EpisodeArtifacts,
    ],
    client: InferenceClient,
    env_factory: Callable[..., Any] = create_robocasa_env,
    video_saver: Callable[..., Any] | None = None,
    future_video_saver: Callable[..., Any] | None = None,
) -> dict[str, Any]:
    """Run independent episodes and write their records, videos, and aggregate result.

    Args:
        cfg: Scene, policy query, and output settings shared by the episodes.
        run_episode: Collector called with a reset environment and its sampled instruction.
        client: Policy client shared across episodes.
        env_factory: Creates the environment that the batch closes after each episode.
        video_saver: Writer for observed frames. Defaults to the RoboCasa video helper.
        future_video_saver: Writer for videos that include predicted views.

    Returns:
        The aggregate result with per-episode verdicts and counts.
    """
    validate_config(cfg)
    seed_everywhere(cfg.seed)
    if video_saver is None or future_video_saver is None:
        try:
            from cosmos_policy.experiments.robot.robocasa.robocasa_utils import (
                save_rollout_video,
                save_rollout_video_with_future_image_predictions,
            )
        except ImportError as exc:
            raise RuntimeError(
                "official RoboCasa video helpers are unavailable"
            ) from exc
        video_saver = video_saver or save_rollout_video
        future_video_saver = (
            future_video_saver or save_rollout_video_with_future_image_predictions
        )

    cfg.output_dir.mkdir(parents=True, exist_ok=True)
    rollout_dir = cfg.output_dir / "rollout_data" / f"{cfg.task_name}--{cfg.run_id}"
    rollout_dir.mkdir(parents=True, exist_ok=True)
    result_path = cfg.output_dir / "result.json"
    episodes: list[EpisodeResult] = []

    with (
        (cfg.output_dir / "eval.log").open(
            "a", encoding="utf-8", buffering=1
        ) as log_file,
        (cfg.output_dir / "queries.jsonl").open(
            "a", encoding="utf-8", buffering=1
        ) as query_log,
    ):
        for episode_idx in range(cfg.num_trials_per_task):
            environment_seed = (cfg.seed + episode_idx) * 256
            env = env_factory(cfg, seed=environment_seed, episode_idx=episode_idx)
            try:
                # Reset exactly once. The language must be read after this reset because
                # RoboCasa can change the sampled task instance during reset.
                env.reset()
                task_description = env.get_ep_meta()["lang"]
                if not isinstance(task_description, str) or not task_description:
                    raise RuntimeError(
                        "RoboCasa returned an invalid post-reset language instruction"
                    )
                log_file.write(f"Starting episode {episode_idx}: {task_description}\n")
                artifacts = run_episode(
                    cfg,
                    env,
                    task_description,
                    client,
                    episode_idx,
                    query_log,
                    log_file,
                )
                _save_episode_videos(
                    cfg,
                    artifacts,
                    rollout_dir,
                    log_file,
                    video_saver,
                    future_video_saver,
                )
                episodes.append(artifacts.result)
            finally:
                env.close()

            successes = sum(int(item.success) for item in episodes)
            partial = _result_document(cfg, episodes, complete=False)
            atomic_write_json(result_path, partial)
            log_file.write(f"Success: {episodes[-1].success}\n")
            log_file.write(f"# episodes completed so far: {len(episodes)}\n")
            log_file.write(
                f"# successes: {successes} ({successes / len(episodes) * 100:.1f}%)\n"
            )

    result = _result_document(cfg, episodes, complete=True)
    atomic_write_json(result_path, result)
    return result


def _result_document(
    cfg: RemoteEvalConfig,
    episodes: list[EpisodeResult],
    *,
    complete: bool,
) -> dict[str, Any]:
    successes = sum(int(item.success) for item in episodes)
    total = len(episodes)
    return {
        "complete": complete and total == cfg.num_trials_per_task,
        "episodes": [asdict(item) for item in episodes],
        "num_queries_best_of_n": cfg.num_queries_best_of_n,
        "run_id": cfg.run_id,
        "seed": cfg.seed,
        "success_rate": successes / total if total else 0.0,
        "task_name": cfg.task_name,
        "total_episodes": total,
        "total_successes": successes,
        "validated": complete and total == cfg.num_trials_per_task,
    }


def _default_run_id(task_name: str, seed: int) -> str:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    task_slug = re.sub(r"[^A-Za-z0-9_.-]+", "-", task_name).strip("-")
    digest = hashlib.sha256(f"{task_name}:{seed}:{stamp}".encode()).hexdigest()[:8]
    return f"{task_slug}-seed{seed}-{stamp}-{digest}"


def run_batch_from_options(args, run_evaluation: Callable) -> int:
    """Build the batch configuration, check server health, and run the recorded evaluation."""
    run_id = args.run_id or _default_run_id(args.task_name, args.seed)
    cfg = RemoteEvalConfig(
        task_name=args.task_name,
        seed=args.seed,
        num_trials_per_task=args.num_trials_per_task,
        server_url=args.server_url,
        output_dir=args.output_dir,
        run_id=run_id,
        num_queries_best_of_n=args.num_queries_best_of_n,
        query_seed_stride=args.query_seed_stride,
        chunk_size=args.chunk_size,
        num_open_loop_steps=args.num_open_loop_steps,
        num_denoising_steps_action=args.num_denoising_steps_action,
        request_future_images=args.request_future_images,
        obj_instance_split=args.obj_instance_split,
        layout_and_style_ids=args.layout_and_style_ids,
        flip_images=args.flip_images,
        controller_configs_path=args.controller_configs_path,
    )
    client = CosmosPolicyClient(
        cfg.server_url,
        timeout_seconds=args.timeout_seconds,
        retries=args.retries,
    )
    health = client.health()
    if health.get("status") != "ok":
        raise RuntimeError(f"remote Cosmos Policy server is unhealthy: {health!r}")
    from robouse_rsi.evaluation.runners.recording import run_recorded_evaluation

    result = run_recorded_evaluation(run_evaluation, cfg, client=client)
    print(f"Success rate: {result['success_rate']:.4f}")
    print(f"Total episodes: {result['total_episodes']}")
    print(f"Total successes: {result['total_successes']}")
    print(json.dumps(result, sort_keys=True))
    return 0
