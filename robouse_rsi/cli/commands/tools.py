from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from robouse_rsi.config.runtime.cli_defaults import command_default, command_defaults

_HARNESS_RPC_WITHOUT_ARGUMENTS = {
    "reset": "reset_to_failure",
    "reset-steps": "reset_step_counter",
    "quit": "harness_quit",
    "round-status": "harness_round_status",
    "state-digest": "harness_state_digest",
    "reset-window": "reset_window",
    "release-env": "harness_release_env",
    "meta": "harness_env_meta",
    "state": "harness_read_state_privileged",
    "grasp": "harness_oracle_grasp",
}


def _add_harness_episode_arguments(parser: argparse.ArgumentParser, defaults: dict) -> None:
    parser.add_argument("--task", required=True)
    parser.add_argument("--seed", type=int, default=defaults["seed"])
    parser.add_argument("--episode-index", type=int, default=defaults["episode_index"])


def _harness_parser() -> argparse.ArgumentParser:
    from robouse_rsi.integrations.transport.json_rpc import DEFAULT_ENDPOINT

    parser = argparse.ArgumentParser(
        prog="python -m robouse_rsi harness",
        description="Operator commands for recovery experiments and privileged scoring.",
    )
    parser.add_argument("--endpoint", default=DEFAULT_ENDPOINT)
    subparsers = parser.add_subparsers(dest="cmd", required=True)

    # failure states
    command = subparsers.add_parser(
        "make-failure",
        help="script a clean empty-grasp state (no policy service needed; once per service process)",
    )
    episode_defaults = command_defaults("tools.harness.make-failure")
    _add_harness_episode_arguments(command, episode_defaults)
    command.add_argument(
        "--miss-offset-m",
        type=float,
        default=episode_defaults["miss_offset_m"],
    )
    command.add_argument(
        "--obj-instance-split",
        default=episode_defaults["obj_instance_split"],
    )

    command = subparsers.add_parser(
        "run-to-failure",
        help="run the real policy from t=0 until the oracle declares an eligible failure (PnP: attempted a grasp and missed)",
    )
    episode_defaults = command_defaults("tools.harness.run-to-failure")
    _add_harness_episode_arguments(command, episode_defaults)
    command.add_argument(
        "--max-chunks",
        type=int,
        default=None,
        help="max number of 16-step chunks to run; default is the chunk count for TASK_MAX_STEPS",
    )
    command.add_argument(
        "--obj-instance-split",
        default=episode_defaults["obj_instance_split"],
    )
    command.add_argument(
        "--record-dir",
        default=None,
        help="consistency-probe output dir: per chunk, saves imagined t32 / real t16 / real t32A / real t32E",
    )
    command.add_argument(
        "--no-stop-on-trigger",
        action="store_true",
        help="keep running the full episode after the failure triggers (for building a discrimination dataset with episode-level labels)",
    )

    command = subparsers.add_parser(
        "resume",
        help="run the episode to the end from the current state with the policy -- answers 'did the intervention actually rescue this episode'",
    )
    command.add_argument(
        "--max-steps",
        type=int,
        default=None,
        help="override the episode step budget (default TASK_MAX_STEPS[task]); for short probes only",
    )
    command.add_argument(
        "--frames-dir",
        default=None,
        help="record one frame per chunk and tile them into wam_montage.png in this dir (feedback for the rounds experiment)",
    )

    # orchestration
    subparsers.add_parser(
        "reset",
        help="rewind to the failure state (unlimited, ~8 ms, checked by hash + observation)",
    )
    subparsers.add_parser(
        "reset-steps", help="zero the step counter only; simulation state is untouched"
    )
    command = subparsers.add_parser(
        "open-budget",
        help="open an intervention window (no rewind): set the action budget, optionally disable cosmos",
    )
    command.add_argument("--budget", type=int, required=True)
    command.add_argument("--allow-cosmos", action="store_true")
    # Token: if given, close-budget must pass back the same one. The driver draws a fresh random string per
    # window and the model never sees it, so the "close budget" path cannot be used by the model to drop the server's privilege gate.
    command.add_argument("--control-token", default=None)
    command = subparsers.add_parser(
        "close-budget", help="close the intervention window; returns how many actions it used"
    )
    command.add_argument("--control-token", default=None)
    command = subparsers.add_parser(
        "judge-lock",
        help="judge turn starts: lock privileged methods (there is no budget while judging, so the gate would be open)",
    )
    command.add_argument("--control-token", default=None)
    command = subparsers.add_parser(
        "judge-unlock", help="judge turn ends: unlock; requires the token"
    )
    command.add_argument("--control-token", default=None)

    command = subparsers.add_parser(
        "episode-begin", help="create an episode and stop at t=0 (judge experiment)"
    )
    episode_defaults = command_defaults("tools.harness.episode-begin")
    _add_harness_episode_arguments(command, episode_defaults)
    command.add_argument(
        "--obj-instance-split",
        default=episode_defaults["obj_instance_split"],
    )
    command.add_argument(
        "--max-steps-extra",
        type=int,
        default=episode_defaults["max_steps_extra"],
        help="extra steps on top of the task's default step limit; used for control-arm reruns, see rerun_control.sh",
    )

    command = subparsers.add_parser(
        "advance",
        help="advance the policy by N chunks, saving one frame per chunk (judge experiment)",
    )
    command.add_argument(
        "--num-chunks", type=int, default=command_default("tools.harness.advance", "num_chunks")
    )
    command.add_argument("--frames-dir", required=True)
    command.add_argument("--tag", default=command_default("tools.harness.advance", "tag"))
    # Where privileged ground truth (object_xyz / is_grasped / task_success) is written.
    # **It must never be inside --frames-dir**: that directory's path is written straight into the judge prompt
    # ("image directory $CD"); a judge with Bash would read the oracle with a single ls.
    # Without this argument nothing is written or echoed -- forgetting it only loses post-hoc analysis, it never leaks.
    command.add_argument(
        "--truth-dir",
        default=None,
        help="harness-only: privileged ground truth is written here; discarded if omitted. Do not point it at frames-dir",
    )

    command = subparsers.add_parser(
        "round-begin",
        help="rewind to the failure state and open a round with an action budget (rounds experiment)",
    )
    command.add_argument("--budget", type=int, required=True)
    command.add_argument("--index", type=int, default=None)
    subparsers.add_parser(
        "round-status", help="actions used this round + privileged success predicate"
    )
    # Two subcommands for validation scripts only: state-digest takes a whole-scene fingerprint (rewind fidelity /
    # rerun consistency are judged by it); checkpoint takes a snapshot without opening an intervention window.
    subparsers.add_parser(
        "state-digest",
        help="comparable fingerprint of the whole scene + both arm poses (for validation scripts)",
    )
    command = subparsers.add_parser(
        "checkpoint", help="take a snapshot without opening a window (for validation scripts)"
    )
    command.add_argument("--tag", default=command_default("tools.harness.checkpoint", "tag"))
    subparsers.add_parser(
        "restore-window", help="restore the most recent snapshot (for validation scripts)"
    )
    subparsers.add_parser(
        "reset-window",
        help="return to the state at the start of this intervention and reissue the budget (called by the driver when the model says 'not fixed, start over')",
    )
    subparsers.add_parser(
        "release-env",
        help="drop the current episode so the next one can be created in the same process (control-arm-only runs)",
    )

    command = subparsers.add_parser(
        "restore-snapshot",
        help="restore a captured anchor (cross-process; see the warning in failure_factory)",
    )
    command.add_argument("--anchor-id", required=True)
    command.add_argument("--anchors-jsonl", default=None)

    # privileged reads
    subparsers.add_parser(
        "quit",
        help="make env_service exit after replying (in three-tier mode sim_lane.sh restarts a fresh process)",
    )
    subparsers.add_parser(
        "meta", help="full bookkeeping, including object_name (the model-side meta omits it)"
    )
    subparsers.add_parser(
        "state",
        help="state read with oracle: object_xyz / is_grasped / task_success. For scoring",
    )
    subparsers.add_parser(
        "grasp",
        help="predicates only: is_grasped + task_success (env._check_grasp, privileged)",
    )

    command = subparsers.add_parser(
        "unproject-batch", help="unproject several pixels at once (harness convenience)"
    )
    command.add_argument("--rows", nargs="+", type=int, required=True)
    command.add_argument("--cols", nargs="+", type=int, required=True)
    command.add_argument(
        "--camera",
        default=command_default("tools.harness.unproject-batch", "camera"),
        choices=["primary", "secondary", "wrist"],
    )
    return parser


def harness(argv=None) -> None:
    args = _harness_parser().parse_args(argv)
    from robouse_rsi.cli.output import emit
    from robouse_rsi.integrations.transport.json_rpc import call
    from robouse_rsi.runtime.recording.evidence import save_advance, save_resume

    endpoint = args.endpoint

    if args.cmd in _HARNESS_RPC_WITHOUT_ARGUMENTS:
        emit(call(endpoint, _HARNESS_RPC_WITHOUT_ARGUMENTS[args.cmd]))
    elif args.cmd == "make-failure":
        emit(
            call(
                endpoint,
                "make_failure",
                task=args.task,
                seed=args.seed,
                episode_index=args.episode_index,
                miss_offset_m=args.miss_offset_m,
                obj_instance_split=args.obj_instance_split,
            )
        )
    elif args.cmd == "run-to-failure":
        emit(
            call(
                endpoint,
                "run_episode_to_failure",
                task=args.task,
                seed=args.seed,
                episode_index=args.episode_index,
                max_chunks=args.max_chunks,
                obj_instance_split=args.obj_instance_split,
                record_dir=args.record_dir,
                stop_on_trigger=not args.no_stop_on_trigger,
            )
        )
    elif args.cmd == "resume":
        if args.frames_dir:
            response = call(
                endpoint, "resume_episode", max_steps=args.max_steps, record_frames=True
            )
            emit(save_resume(response, args.frames_dir))
        else:
            emit(call(endpoint, "resume_episode", max_steps=args.max_steps))
    elif args.cmd == "open-budget":
        emit(
            call(
                endpoint,
                "harness_open_action_budget",
                budget=args.budget,
                allow_cosmos=bool(args.allow_cosmos),
                control_token=args.control_token,
            )
        )
    elif args.cmd == "close-budget":
        emit(call(endpoint, "harness_close_action_budget", control_token=args.control_token))
    elif args.cmd == "judge-lock":
        emit(call(endpoint, "harness_judge_lock", control_token=args.control_token))
    elif args.cmd == "judge-unlock":
        emit(call(endpoint, "harness_judge_unlock", control_token=args.control_token))
    elif args.cmd == "episode-begin":
        emit(
            call(
                endpoint,
                "harness_episode_begin",
                task=args.task,
                seed=args.seed,
                episode_index=args.episode_index,
                obj_instance_split=args.obj_instance_split,
                max_steps_extra=getattr(args, "max_steps_extra", 0) or 0,
            )
        )
    elif args.cmd == "advance":
        response = call(endpoint, "harness_advance", num_chunks=args.num_chunks)
        emit(save_advance(response, args.frames_dir, tag=args.tag, truth_dir=args.truth_dir))
    elif args.cmd == "round-begin":
        emit(call(endpoint, "harness_round_begin", budget=args.budget, round_index=args.index))
    elif args.cmd == "checkpoint":
        emit(call(endpoint, "harness_checkpoint", tag=args.tag))
    elif args.cmd == "restore-window":
        emit(call(endpoint, "restore_snapshot", which="window"))
    elif args.cmd == "restore-snapshot":
        emit(
            call(
                endpoint,
                "restore_snapshot",
                anchor_id=args.anchor_id,
                anchors_jsonl=args.anchors_jsonl,
            )
        )
    elif args.cmd == "unproject-batch":
        emit(call(endpoint, "unproject_batch", rows=args.rows, cols=args.cols, camera=args.camera))


def _model_call(endpoint, method, timeout=1800.0, **kwargs):
    from robouse_rsi.execution.tools.remote import connect_tools
    from robouse_rsi.integrations.transport.json_rpc import JsonRpcError

    try:
        return connect_tools(endpoint, timeout=timeout).invoke(method, **kwargs)
    except (JsonRpcError, ValueError, TypeError) as exc:
        _model_die(str(exc))


def _model_die(msg: str) -> None:
    print(json.dumps({"ok": False, "error": msg}), file=sys.stderr)
    raise SystemExit(1)


def _model_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m robouse_rsi tools",
        description="Model-facing command adapter for tools.ModelAPI.",
    )
    parser.add_argument("--endpoint", default="http://127.0.0.1:8420")
    subparsers = parser.add_subparsers(dest="cmd", required=True)

    subparsers.add_parser(
        "meta",
        help="task instruction and bookkeeping (no object name -- a VLM does not get it either)",
    )

    subparsers.add_parser(
        "state", help="end-effector pose / gripper width / step count. Never includes the oracle"
    )

    command = subparsers.add_parser(
        "nudge",
        help="relative displacement (m, world frame). Small correction: keeps the pose the policy chose and only offsets it",
    )
    command.add_argument("--dxyz", nargs=3, type=float, required=True)
    command.add_argument(
        "--gripper",
        default=command_default("tools.model.nudge", "gripper"),
        help="hold | open | close | number",
    )

    command = subparsers.add_parser(
        "render", help="three-camera RGB (512) + primary-camera depth + camera parameters"
    )
    command.add_argument("--out-dir", default=command_default("tools.model.render", "out_dir"))

    command = subparsers.add_parser("unproject", help="pixel -> world coordinates")
    command.add_argument("--row", type=int, required=True)
    command.add_argument("--col", type=int, required=True)
    command.add_argument(
        "--camera",
        default=command_default("tools.model.unproject", "camera"),
        choices=["primary", "secondary", "wrist"],
    )

    command = subparsers.add_parser(
        "move-to",
        help="OSC servo to world coordinates. At most 5 cm per call; relaxed to 60 cm (retracing the path) when the target is "
        "within 8 cm of any point in state's visited_points / grasp_attempts",
    )
    command.add_argument("--xyz", nargs=3, type=float, required=True)
    command.add_argument(
        "--gripper",
        default=command_default("tools.model.move-to", "gripper"),
        help="hold | open | close | number",
    )

    subparsers.add_parser(
        "reset",
        help="return to the state at the start of this intervention and reissue an action budget. At most 5 times per episode",
    )

    command = subparsers.add_parser("lift", help="raise/lower along world z")
    command.add_argument("--dz", type=float, required=True)
    command.add_argument("--gripper", default=command_default("tools.model.lift", "gripper"))

    command = subparsers.add_parser(
        "rotate",
        help="wrist rotation (axis-angle, radians). At most 0.35 rad (about 20 deg) per call, clipped by the server",
    )
    command.add_argument("--drot", nargs=3, type=float, required=True, metavar=("RX", "RY", "RZ"))
    command.add_argument(
        "--gripper",
        default=command_default("tools.model.rotate", "gripper"),
        help="hold | open | close | number",
    )

    command = subparsers.add_parser("gripper", help="open/close")
    command.add_argument("action", choices=["open", "close"])

    command = subparsers.add_parser(
        "exec-plan",
        help="hand a plan of <=8 primitives to the server for sequential execution. Stops and returns at a checkpoint or an anomaly",
    )
    command.add_argument("--plan-file", required=True, help="JSON file: array of steps")
    command.add_argument(
        "--frames-dir",
        default=None,
        help="save the three-camera images from the stopping moment here",
    )

    command = subparsers.add_parser(
        "cosmos",
        help="run Cosmos closed-loop from the current state. prompt/seed/candidate count are set by the service, not by your parameters",
    )
    command.add_argument(
        "--num-chunks", type=int, default=command_default("tools.model.cosmos", "num_chunks")
    )
    command.add_argument("--out-dir", default=command_default("tools.model.cosmos", "out_dir"))
    return parser


def _gripper_value(value):
    return {"open": -1.0, "close": 1.0}.get(value, value)


def model(argv=None) -> None:
    args = _model_parser().parse_args(argv)
    from robouse_rsi.cli.output import emit
    from robouse_rsi.utils.image.montage import write_camera_strip
    from robouse_rsi.utils.image.png import write_png

    endpoint = args.endpoint

    if args.cmd == "meta":
        emit(_model_call(endpoint, "env_meta"))
    elif args.cmd == "state":
        # No arguments. Masking happens on the server, not by dropping fields here -- no flag can lift it
        emit(_model_call(endpoint, "read_state"))
    elif args.cmd == "nudge":
        emit(
            _model_call(
                endpoint, "nudge", dxyz=list(args.dxyz), gripper=_gripper_value(args.gripper)
            )
        )
    elif args.cmd == "render":
        output_dir = Path(args.out_dir)
        output_dir.mkdir(parents=True, exist_ok=True)
        response = _model_call(endpoint, "render")
        image_paths = {}
        for camera_name, image in (response.get("rgb") or {}).items():
            image_path = output_dir / f"{camera_name}.png"
            write_png(image_path, image)
            image_paths[camera_name] = str(image_path.resolve())
        summary = {
            "images": image_paths,
            "cameras": list((response.get("cameras") or {}).keys()),
            "size": response.get("size"),
        }
        depth = response.get("depth")
        if depth:
            depth_values = [
                value for row in depth for value in row if isinstance(value, (int, float))
            ]
            if depth_values:
                summary["depth_range_m"] = [
                    round(min(depth_values), 4),
                    round(max(depth_values), 4),
                ]
            # The full depth map is neither saved nor echoed: a 512x512 float array is 5 MB, a disaster to read
            # into context, and unproject is enough for localisation (it looks up depth on the server).
            summary["depth"] = "summarized; use `unproject` for 3D points"
        emit(summary)
    elif args.cmd == "unproject":
        emit(_model_call(endpoint, "unproject", row=args.row, col=args.col, camera=args.camera))
    elif args.cmd == "move-to":
        emit(
            _model_call(
                endpoint, "move_to", xyz=list(args.xyz), gripper=_gripper_value(args.gripper)
            )
        )
    elif args.cmd == "reset":
        emit(_model_call(endpoint, "reset_window"))
    elif args.cmd == "lift":
        emit(_model_call(endpoint, "lift", dz=args.dz, gripper=_gripper_value(args.gripper)))
    elif args.cmd == "rotate":
        emit(
            _model_call(
                endpoint, "rotate", drot=list(args.drot), gripper=_gripper_value(args.gripper)
            )
        )
    elif args.cmd == "gripper":
        emit(_model_call(endpoint, "gripper", action=args.action))
    elif args.cmd == "exec-plan":
        plan = json.loads(Path(args.plan_file).read_text())
        if isinstance(plan, dict):  # allow passing a judge turn's whole JSON directly
            plan = plan.get("plan") or []
        response = _model_call(endpoint, "execute_plan", plan=plan)
        # Frames are not echoed (a few MB of arrays in context is a disaster); they are saved and only paths are reported.
        frames = response.pop("frames", None) or {}
        response.pop("cameras", None)
        if args.frames_dir and frames:
            output_dir = Path(args.frames_dir)
            output_dir.mkdir(parents=True, exist_ok=True)
            response.update(write_camera_strip(frames, output_dir / "checkpoint.png"))
        emit(response)
    elif args.cmd == "cosmos":
        output_dir = Path(args.out_dir)
        output_dir.mkdir(parents=True, exist_ok=True)
        response = _model_call(endpoint, "call_cosmos", num_chunks=args.num_chunks)
        # The server returns list[{camera: HxWx3}], one entry per chunk -- not a flat list of images.
        # imagined = what Cosmos expected to happen, real = what actually happened; comparing them is the basis for
        # spotting "grasped in imagination, missed in reality" -- with the privileged predicate gone, this is one of the model's
        # main ways to judge success (the other is state's gripper_width plus render before and after lift).
        image_paths = {}
        for key, tag in (("imagined_frames", "imagined"), ("real_frames", "real")):
            frames = response.get(key)
            if not isinstance(frames, list):
                continue
            for chunk_index, camera_frames in enumerate(frames):
                if not isinstance(camera_frames, dict):
                    continue
                for camera_name, image in camera_frames.items():
                    try:
                        image_path = output_dir / f"{tag}_chunk{chunk_index}_{camera_name}.png"
                        write_png(image_path, image)
                        image_paths[f"{tag}_chunk{chunk_index}_{camera_name}"] = str(
                            image_path.resolve()
                        )
                    except Exception as exc:
                        image_paths[f"{tag}_chunk{chunk_index}_{camera_name}"] = (
                            f"<unwritable: {exc}>"
                        )
        emit(
            {
                field_name: value
                for field_name, value in response.items()
                if field_name not in ("imagined_frames", "real_frames")
            }
            | {"frames": image_paths}
        )
