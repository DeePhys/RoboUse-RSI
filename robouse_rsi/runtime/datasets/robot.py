"""Write actual sensor/action pairs through the official LeRobot dataset API."""

from pathlib import Path

import numpy as np

from robouse_rsi.evaluation.records.experiments import resolve_artifact

ROBOT_FORMAT = "lerobot-v3-video-v1"


def video_encoder():
    from lerobot.configs.video import RGBEncoderConfig

    # CPU encoding, browser-playable MP4; original RGB remains in raw evidence.
    return RGBEncoderConfig(vcodec="h264", pix_fmt="yuv420p", crf=18, g=2)


def transitions(rows):
    explicit = [
        {**r["data"], "sequence": r["sequence"]} for r in rows if r["event"] == "robot.transition"
    ]
    if explicit:
        return explicit
    # Compatibility with recorded RoboDojo service calls. A successful execute
    # needs both surrounding observations; rejected/unfinished calls are excluded.
    before = None
    pending = None
    calls = {}
    frames = []
    for row in rows:
        if row["category"] != "benchmark":
            continue
        d = row["data"]
        if d.get("operation") == "execute":
            if row["event"] == "call.started":
                if pending is not None:
                    raise ValueError(
                        "Missing observation between executed controls; cannot form LeRobot frames"
                    )
                calls[row["operation_id"]] = d.get("input_ref")
            elif row["event"] == "call.completed":
                pending = calls.pop(row["operation_id"], None)
            elif row["event"] == "call.failed":
                calls.pop(row["operation_id"], None)
                pending = None
        elif d.get("operation") == "observe" and row["event"] == "call.completed":
            observation = d.get("output_ref")
            if pending is not None and before is not None:
                # This legacy path is intentionally limited to the documented
                # single-action RoboDojo wire schema, never an arbitrary chunk.
                if (
                    isinstance(before, dict)
                    and "vision" in before
                    and isinstance(pending, dict)
                    and any(k in pending for k in ("left_ee_pose", "left_arm_joint_state"))
                ):
                    frames.append(
                        {
                            "observation": before,
                            "action": pending,
                            "next_observation": observation,
                            "fps": before.get("additional_info", {}).get("frequency"),
                            "action_schema": {
                                "interface": "RoboDojo.take_action",
                                "representation": "native_command",
                            },
                            "source": "recorded_environment_execute",
                            "sequence": row["sequence"],
                        }
                    )
                pending = None
            before = observation
    return frames


def training_frames(frames, rows):
    """Filter proven harness holds, never infer their origin from small motion.

    Raw transitions remain untouched. Historical ICL holds have a dispatch and
    a completion receipt around exactly one transition; only that bounded pair
    establishes provenance. Explicit adapters may set action_source directly.
    """
    marked = {}
    pending = {}
    for row in rows:
        if row["category"] != "runtime" or row["event"] != "safety_holds":
            continue
        record = row["data"].get("record", {})
        if record.get("event") == "dispatched":
            pending[record.get("step")] = row["sequence"]
        elif record.get("type") == "local_safety_hold_result" and record.get("executed") is True:
            interval = record.get("executed_step_interval", [])
            if len(interval) != 2 or interval[1] != interval[0] + 1:
                raise ValueError("Invalid harness hold receipt; retain raw logs for review")
            dispatched = pending.pop(interval[0], None)
            if dispatched is None:
                continue  # No guessing from a receipt without its dispatch.
            candidates = [f for f in frames if dispatched < f["sequence"] < row["sequence"]]
            if len(candidates) != 1:
                raise ValueError("Ambiguous harness hold transition; retain raw logs for review")
            marked[candidates[0]["sequence"]] = "harness_safety_hold"
    kept, excluded = [], []
    executed_index = 0
    for frame in frames:
        observation = frame["observation"]
        step = observation.get(
            "step", observation.get("astra_meta", {}).get("step", executed_index)
        )
        if frame.get("executed") is not False:
            executed_index += 1
        reason = marked.get(frame["sequence"])
        if frame.get("executed") is False:
            reason = "not_executed"
        elif frame.get("action_source") == "harness_safety_hold":
            reason = "harness_safety_hold"
        if reason:
            excluded.append(
                {
                    "source_event_sequence": frame["sequence"],
                    "control_step": step,
                    "reason": reason,
                }
            )
        else:
            kept.append({**frame, "control_step": step})
    return kept, {
        "candidate_frames": len(frames),
        "retained_frames": len(kept),
        "excluded": excluded,
        "rule": "exclude_unexecuted_and_proven_harness_holds_v1",
    }


def observation_parts(raw):
    state = raw.get("robot_state", raw.get("state", {}))
    if "vision" in raw:
        images = {
            k: v["color"] for k, v in raw["vision"].items() if isinstance(v, dict) and "color" in v
        }
    else:
        images = raw.get("images", {})
    return state, images, str(raw.get("instruction", ""))


def flatten(value, prefix=""):
    values, names = [], []
    if isinstance(value, dict):
        for key in sorted(value):
            v, n = flatten(value[key], f"{prefix}.{key}" if prefix else key)
            values.extend(v)
            names.extend(n)
    else:
        array = np.asarray(value)
        if array.dtype.kind not in "biuf" or not np.isfinite(array).all():
            raise ValueError(f"Non-numeric or non-finite robot field: {prefix}")
        values.extend(array.reshape(-1).tolist())
        names.extend(f"{prefix}[{i}]" for i in range(array.size))
    if not names:
        raise ValueError("Robot state/action is empty")
    return values, names


def remove_empty_image_directories(directory):
    """Remove empty image staging folders after the official writer finalizes."""
    images = Path(directory) / "images"
    if images.is_dir():
        for path in sorted(images.rglob("*"), key=lambda p: len(p.parts), reverse=True):
            if path.is_dir() and not any(path.iterdir()):
                path.rmdir()
        if not any(images.iterdir()):
            images.rmdir()


def split_segments(root, frames, *, instruction_conditioned=False):
    """Never train across changes of action schema, control gaps or instructions."""
    segments = []
    for frame in frames:
        signature = (
            flatten(resolve_artifact(root, frame["action"]))[1],
            frame.get("action_schema"),
            frame.get("fps"),
            frame.get("instruction_id") if instruction_conditioned else None,
        )
        if (
            not segments
            or signature != segments[-1][0]
            or frame["control_step"] != segments[-1][1][-1]["control_step"] + 1
        ):
            segments.append((signature, []))
        segments[-1][1].append(frame)
    return [group for _, group in segments]


def recorded_action_schema(frame, names):
    """Expose the recorded action layout, keeping conflicting declarations visible."""
    schema = dict(frame.get("action_schema") or {})
    if isinstance(frame["action"], dict):
        fields = sorted(frame["action"])
        if schema.get("fields") is not None and schema["fields"] != fields:
            schema["declared_fields"] = schema["fields"]
        schema["fields"] = fields
    schema["names"] = names
    return schema


def write_robot(root, episode_id, frames, *, control_offset=0, product="robot"):
    from lerobot.datasets.lerobot_dataset import LeRobotDataset

    root = Path(root)
    if not frames:
        return None
    fps = frames[0].get("fps")
    if type(fps) not in (int, float) or fps <= 0 or int(fps) != fps:
        raise ValueError("LeRobot recording requires an explicit integer control frequency")
    if any(f.get("fps") != fps for f in frames):
        raise ValueError("Control frequency changed within the episode")
    first = resolve_artifact(root, frames[0])
    state, images, _ = observation_parts(first["observation"])
    _, state_names = flatten(state)
    _, action_names = flatten(first["action"])
    features = {
        "observation.state": {
            "dtype": "float32",
            "shape": (len(state_names),),
            "names": state_names,
        },
        "action": {"dtype": "float32", "shape": (len(action_names),), "names": action_names},
        "next.observation.state": {
            "dtype": "float32",
            "shape": (len(state_names),),
            "names": state_names,
        },
        "robouse_rsi.control_step": {"dtype": "int64", "shape": (1,), "names": ["control_step"]},
    }
    for key, image in images.items():
        image = np.asarray(image)
        if image.ndim != 3 or image.shape[-1] != 3 or image.dtype != np.uint8:
            raise ValueError(f"Camera {key} must provide RGB uint8 HWC images")
        features[f"observation.images.{key}"] = {
            "dtype": "video",
            "shape": image.shape,
            "names": ["height", "width", "channel"],
        }
    if product not in {"robot", "robot_instruction"}:
        raise ValueError("Unknown robot training product")
    if product == "robot_instruction" and (
        not isinstance(first.get("instruction"), str)
        or not first["instruction"].strip()
        or any(f.get("instruction") != first["instruction"] for f in frames)
        or any(f.get("instruction_id") != first.get("instruction_id") for f in frames)
    ):
        raise ValueError("Instruction-conditioned segments need one verified instruction")
    directory = root / product / episode_id
    dataset = LeRobotDataset.create(
        repo_id=f"robouse_rsi/{episode_id.replace(chr(47), chr(45))}",
        root=directory,
        fps=int(fps),
        features=features,
        robot_type=str(first.get("action_schema", {}).get("interface", "unknown")),
        use_videos=True,
        video_backend="pyav",
        rgb_encoder=video_encoder(),
    )
    try:
        for index, encoded in enumerate(frames):
            frame = resolve_artifact(root, encoded)
            state, images, task = observation_parts(frame["observation"])
            if product == "robot_instruction":
                task = frame["instruction"]
            next_state, _, _ = observation_parts(frame["next_observation"])
            state, frame_state_names = flatten(state)
            action, frame_action_names = flatten(frame["action"])
            next_state, next_state_names = flatten(next_state)
            if (
                frame_state_names != state_names
                or next_state_names != state_names
                or frame_action_names != action_names
            ):
                raise ValueError("State/action schema changed; use separate LeRobot datasets")
            if frame.get("action_schema") != first.get("action_schema"):
                raise ValueError("Action semantics changed within the trajectory")
            if set(images) != {
                k.removeprefix("observation.images.")
                for k in features
                if k.startswith("observation.images.")
            }:
                raise ValueError("Camera set changed within the trajectory")
            dataset.add_frame(
                {
                    "observation.state": np.asarray(state, dtype=np.float32),
                    "action": np.asarray(action, dtype=np.float32),
                    "next.observation.state": np.asarray(next_state, dtype=np.float32),
                    "robouse_rsi.control_step": np.asarray(
                        [
                            frame.get(
                                "control_step",
                                frame["observation"].get("step", index + control_offset),
                            )
                        ],
                        dtype=np.int64,
                    ),
                    **{f"observation.images.{k}": np.asarray(v) for k, v in images.items()},
                    "task": task,
                }
            )
        dataset.save_episode()
    finally:
        dataset.finalize()
    remove_empty_image_directories(directory)
    # Independent public-reader validation before removing any staging evidence.
    restored = LeRobotDataset(
        f"robouse_rsi/{episode_id.replace(chr(47), chr(45))}", root=directory, video_backend="pyav"
    )
    if len(restored) != len(frames):
        raise ValueError("LeRobot frame count differs from executed actions")
    for index in range(len(frames)):
        # Numeric checks do not repeatedly seek/decode every camera.
        sample = restored.hf_dataset[index]
        action = np.asarray(sample["action"]).reshape(-1)
        expected, _ = flatten(resolve_artifact(root, frames[index]["action"]))
        if action.size != len(action_names) or not np.allclose(
            action, expected, rtol=1e-6, atol=1e-7
        ):
            raise ValueError("LeRobot action values did not round trip")
    validate_videos(restored)
    return {
        "format": ROBOT_FORMAT,
        "path": directory.relative_to(root).as_posix(),
        "frames": len(frames),
        "fps": int(fps),
        "control_start": control_offset,
        "image_storage": "mp4_h264" if images else "none",
        "action_schema": recorded_action_schema(first, action_names),
        "conditioning": "model_instruction" if product == "robot_instruction" else "task",
        "control_end_exclusive": frames[-1]["control_step"] + 1,
        "source_event_sequences": [f["sequence"] for f in frames],
        "timebase": "control_step/fps; excludes model inference waiting time",
    }


def validate_videos(dataset):
    """Check every video frame/timestamp and sample the official public reader."""
    import av

    for key in dataset.meta.video_keys:
        expected_shape = tuple(dataset.meta.features[key]["shape"])
        count = 0
        for path in sorted((dataset.root / "videos" / key).rglob("*.mp4")):
            with av.open(str(path)) as container:
                stream = container.streams.video[0]
                if float(stream.average_rate) != dataset.fps:
                    raise ValueError(f"Camera {key} video FPS differs from controls")
                for local_index, frame in enumerate(container.decode(stream)):
                    if (frame.height, frame.width, 3) != expected_shape:
                        raise ValueError(f"Camera {key} video dimensions changed")
                    if abs(float(frame.time) - local_index / dataset.fps) > 1e-4:
                        raise ValueError(f"Camera {key} video has missing/reordered timestamps")
                    count += 1
        if count != len(dataset):
            raise ValueError(f"Camera {key} video frame count differs from controls")
    if dataset.meta.video_keys:
        for index in sorted({0, len(dataset) // 2, len(dataset) - 1}):
            sample = dataset[index]
            for key in dataset.meta.video_keys:
                height, width, channels = dataset.meta.features[key]["shape"]
                if tuple(sample[key].shape) != (channels, height, width):
                    raise ValueError(f"Camera {key} failed official reader validation")
