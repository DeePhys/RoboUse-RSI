"""CLI command handlers for tools; no domain implementation lives here."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from openrsi.config.cli_defaults import command_default


def harness(argv=None) -> None:
    from openrsi.cli.output import emit
    from openrsi.integrations.transport.json_rpc import DEFAULT_ENDPOINT, call
    from openrsi.runtime.evidence import save_advance, save_resume

    ap = argparse.ArgumentParser(
        prog="harness",
        description="Operator commands for recovery experiments and privileged scoring.\n\nModel-facing commands use tools.ModelAPI; this separate entrypoint exposes\noperator RPCs. Runtime owns evidence persistence and context formatting.".split(
            "\n"
        )[0],
    )
    ap.add_argument("--endpoint", default=DEFAULT_ENDPOINT)
    sub = ap.add_subparsers(dest="cmd", required=True)

    # ---- failure states -------------------------------------------------
    p = sub.add_parser(
        "make-failure",
        help="script a clean empty-grasp state (no policy service needed; once per service process)",
    )
    p.add_argument("--task", required=True)
    p.add_argument(
        "--seed", type=int, default=command_default("tools.harness.make-failure", "seed")
    )
    p.add_argument(
        "--episode-index",
        type=int,
        default=command_default("tools.harness.make-failure", "episode_index"),
    )
    p.add_argument(
        "--miss-offset-m",
        type=float,
        default=command_default("tools.harness.make-failure", "miss_offset_m"),
    )
    p.add_argument(
        "--obj-instance-split",
        default=command_default("tools.harness.make-failure", "obj_instance_split"),
    )

    p = sub.add_parser(
        "run-to-failure",
        help="run the real policy from t=0 until the oracle declares an eligible failure (PnP: attempted a grasp and missed)",
    )
    p.add_argument("--task", required=True)
    p.add_argument(
        "--seed", type=int, default=command_default("tools.harness.run-to-failure", "seed")
    )
    p.add_argument(
        "--episode-index",
        type=int,
        default=command_default("tools.harness.run-to-failure", "episode_index"),
    )
    p.add_argument(
        "--max-chunks",
        type=int,
        default=None,
        help="max number of 16-step chunks to run; default is the chunk count for TASK_MAX_STEPS",
    )
    p.add_argument(
        "--obj-instance-split",
        default=command_default("tools.harness.run-to-failure", "obj_instance_split"),
    )
    p.add_argument(
        "--record-dir",
        default=None,
        help="consistency-probe output dir: per chunk, saves imagined t32 / real t16 / real t32A / real t32E",
    )
    p.add_argument(
        "--no-stop-on-trigger",
        action="store_true",
        help="keep running the full episode after the failure triggers (for building a discrimination dataset with episode-level labels)",
    )

    p = sub.add_parser(
        "resume",
        help="run the episode to the end from the current state with the policy -- answers 'did the intervention actually rescue this episode'",
    )
    p.add_argument(
        "--max-steps",
        type=int,
        default=None,
        help="override the episode step budget (default TASK_MAX_STEPS[task]); for short probes only",
    )
    p.add_argument(
        "--frames-dir",
        default=None,
        help="record one frame per chunk and tile them into wam_montage.png in this dir (feedback for the rounds experiment)",
    )

    # ---- orchestration ----------------------------------------------------
    sub.add_parser(
        "reset",
        help="rewind to the failure state (unlimited, ~8 ms, checked by hash + observation)",
    )
    sub.add_parser("reset-steps", help="zero the step counter only; simulation state is untouched")
    p = sub.add_parser(
        "open-budget",
        help="open an intervention window (no rewind): set the action budget, optionally disable cosmos",
    )
    p.add_argument("--budget", type=int, required=True)
    p.add_argument("--allow-cosmos", action="store_true")
    # Token: if given, close-budget must pass back the same one. The driver draws a fresh random string per
    # window and the model never sees it, so the "close budget" path cannot be used by the model to drop the server's privilege gate.
    p.add_argument("--control-token", default=None)
    p = sub.add_parser(
        "close-budget", help="close the intervention window; returns how many actions it used"
    )
    p.add_argument("--control-token", default=None)
    p = sub.add_parser(
        "judge-lock",
        help="judge turn starts: lock privileged methods (there is no budget while judging, so the gate would be open)",
    )
    p.add_argument("--control-token", default=None)
    p = sub.add_parser("judge-unlock", help="judge turn ends: unlock; requires the token")
    p.add_argument("--control-token", default=None)

    p = sub.add_parser("episode-begin", help="create an episode and stop at t=0 (judge experiment)")
    p.add_argument("--task", required=True)
    p.add_argument(
        "--seed", type=int, default=command_default("tools.harness.episode-begin", "seed")
    )
    p.add_argument(
        "--episode-index",
        type=int,
        default=command_default("tools.harness.episode-begin", "episode_index"),
    )
    p.add_argument(
        "--obj-instance-split",
        default=command_default("tools.harness.episode-begin", "obj_instance_split"),
    )
    p.add_argument(
        "--max-steps-extra",
        type=int,
        default=command_default("tools.harness.episode-begin", "max_steps_extra"),
        help="extra steps on top of the task's default step limit; used for control-arm reruns, see rerun_control.sh",
    )

    p = sub.add_parser(
        "advance",
        help="advance the policy by N chunks, saving one frame per chunk (judge experiment)",
    )
    p.add_argument(
        "--num-chunks", type=int, default=command_default("tools.harness.advance", "num_chunks")
    )
    p.add_argument("--frames-dir", required=True)
    p.add_argument("--tag", default=command_default("tools.harness.advance", "tag"))
    # Where privileged ground truth (object_xyz / is_grasped / task_success) is written.
    # **It must never be inside --frames-dir**: that directory's path is written straight into the judge prompt
    # ("image directory $CD"); a judge with Bash would read the oracle with a single ls.
    # Without this argument nothing is written or echoed -- forgetting it only loses post-hoc analysis, it never leaks.
    p.add_argument(
        "--truth-dir",
        default=None,
        help="harness-only: privileged ground truth is written here; discarded if omitted. Do not point it at frames-dir",
    )

    p = sub.add_parser(
        "round-begin",
        help="rewind to the failure state and open a round with an action budget (rounds experiment)",
    )
    p.add_argument("--budget", type=int, required=True)
    p.add_argument("--index", type=int, default=None)
    sub.add_parser("round-status", help="actions used this round + privileged success predicate")
    # Two subcommands for validation scripts only: state-digest takes a whole-scene fingerprint (rewind fidelity /
    # rerun consistency are judged by it); checkpoint takes a snapshot without opening an intervention window.
    sub.add_parser(
        "state-digest",
        help="comparable fingerprint of the whole scene + both arm poses (for validation scripts)",
    )
    p = sub.add_parser(
        "checkpoint", help="take a snapshot without opening a window (for validation scripts)"
    )
    p.add_argument("--tag", default=command_default("tools.harness.checkpoint", "tag"))
    sub.add_parser(
        "restore-window", help="restore the most recent snapshot (for validation scripts)"
    )
    sub.add_parser(
        "reset-window",
        help="return to the state at the start of this intervention and reissue the budget (called by the driver when the model says 'not fixed, start over')",
    )
    sub.add_parser(
        "release-env",
        help="drop the current episode so the next one can be created in the same process (control-arm-only runs)",
    )

    p = sub.add_parser(
        "restore-snapshot",
        help="restore a captured anchor (cross-process; see the warning in failure_factory)",
    )
    p.add_argument("--anchor-id", required=True)
    p.add_argument("--anchors-jsonl", default=None)

    # ---- privileged reads ---------------------------------------------------
    sub.add_parser(
        "quit",
        help="make env_service exit after replying (in three-tier mode sim_lane.sh restarts a fresh process)",
    )
    sub.add_parser(
        "meta", help="full bookkeeping, including object_name (the model-side meta omits it)"
    )
    sub.add_parser(
        "state",
        help="state read with oracle: object_xyz / is_grasped / task_success. For scoring",
    )
    sub.add_parser(
        "grasp",
        help="predicates only: is_grasped + task_success (env._check_grasp, privileged)",
    )

    p = sub.add_parser(
        "unproject-batch", help="unproject several pixels at once (harness convenience)"
    )
    p.add_argument("--rows", nargs="+", type=int, required=True)
    p.add_argument("--cols", nargs="+", type=int, required=True)
    p.add_argument(
        "--camera",
        default=command_default("tools.harness.unproject-batch", "camera"),
        choices=["primary", "secondary", "wrist"],
    )

    a = ap.parse_args(argv)
    E = a.endpoint

    if a.cmd == "make-failure":
        emit(
            call(
                E,
                "make_failure",
                task=a.task,
                seed=a.seed,
                episode_index=a.episode_index,
                miss_offset_m=a.miss_offset_m,
                obj_instance_split=a.obj_instance_split,
            )
        )
    elif a.cmd == "run-to-failure":
        emit(
            call(
                E,
                "run_episode_to_failure",
                task=a.task,
                seed=a.seed,
                episode_index=a.episode_index,
                max_chunks=a.max_chunks,
                obj_instance_split=a.obj_instance_split,
                record_dir=a.record_dir,
                stop_on_trigger=not a.no_stop_on_trigger,
            )
        )
    elif a.cmd == "resume":
        if a.frames_dir:
            r = call(E, "resume_episode", max_steps=a.max_steps, record_frames=True)
            emit(save_resume(r, a.frames_dir))
        else:
            emit(call(E, "resume_episode", max_steps=a.max_steps))
    elif a.cmd == "reset":
        emit(call(E, "reset_to_failure"))
    elif a.cmd == "reset-steps":
        emit(call(E, "reset_step_counter"))
    elif a.cmd == "open-budget":
        emit(
            call(
                E,
                "harness_open_action_budget",
                budget=a.budget,
                allow_cosmos=bool(a.allow_cosmos),
                control_token=a.control_token,
            )
        )
    elif a.cmd == "close-budget":
        emit(call(E, "harness_close_action_budget", control_token=a.control_token))
    elif a.cmd == "judge-lock":
        emit(call(E, "harness_judge_lock", control_token=a.control_token))
    elif a.cmd == "judge-unlock":
        emit(call(E, "harness_judge_unlock", control_token=a.control_token))
    elif a.cmd == "episode-begin":
        emit(
            call(
                E,
                "harness_episode_begin",
                task=a.task,
                seed=a.seed,
                episode_index=a.episode_index,
                obj_instance_split=a.obj_instance_split,
                max_steps_extra=getattr(a, "max_steps_extra", 0) or 0,
            )
        )
    elif a.cmd == "quit":
        emit(call(E, "harness_quit"))
    elif a.cmd == "advance":
        r = call(E, "harness_advance", num_chunks=a.num_chunks)
        emit(save_advance(r, a.frames_dir, tag=a.tag, truth_dir=a.truth_dir))
    elif a.cmd == "round-begin":
        emit(call(E, "harness_round_begin", budget=a.budget, round_index=a.index))
    elif a.cmd == "round-status":
        emit(call(E, "harness_round_status"))
    elif a.cmd == "state-digest":
        emit(call(E, "harness_state_digest"))
    elif a.cmd == "checkpoint":
        emit(call(E, "harness_checkpoint", tag=a.tag))
    elif a.cmd == "restore-window":
        emit(call(E, "restore_snapshot", which="window"))
    elif a.cmd == "reset-window":
        emit(call(E, "reset_window"))
    elif a.cmd == "release-env":
        emit(call(E, "harness_release_env"))
    elif a.cmd == "restore-snapshot":
        emit(call(E, "restore_snapshot", anchor_id=a.anchor_id, anchors_jsonl=a.anchors_jsonl))
    elif a.cmd == "meta":
        emit(call(E, "harness_env_meta"))
    elif a.cmd == "state":
        emit(call(E, "harness_read_state_privileged"))
    elif a.cmd == "grasp":
        emit(call(E, "harness_oracle_grasp"))
    elif a.cmd == "unproject-batch":
        emit(call(E, "unproject_batch", rows=a.rows, cols=a.cols, camera=a.camera))


def _model_call(endpoint, method, timeout=1800.0, **kwargs):
    from openrsi.integrations.transport.json_rpc import JsonRpcError
    from openrsi.integrations.transport.tools import connect_tools

    try:
        return connect_tools(endpoint, timeout=timeout).invoke(method, **kwargs)
    except (JsonRpcError, ValueError, TypeError) as exc:
        _model_die(str(exc))


def _model_die(msg: str) -> None:
    print(json.dumps({"ok": False, "error": msg}), file=sys.stderr)
    raise SystemExit(1)


def model(argv=None) -> None:
    from openrsi.cli.output import emit
    from openrsi.utils.image.montage import write_camera_strip
    from openrsi.utils.image.png import write_png

    DEFAULT_ENDPOINT = "http://127.0.0.1:8420"

    ap = argparse.ArgumentParser(
        prog="openrsi tools",
        description="Model-facing command adapter for tools.ModelAPI.\n\nThe tool registry owns permissions and parameter validation. Operator-only\ncommands live in tools_commands.harness. Image helpers save compact tool evidence.".split(
            "\n"
        )[0],
    )
    ap.add_argument("--endpoint", default=DEFAULT_ENDPOINT)
    sub = ap.add_subparsers(dest="cmd", required=True)

    sub.add_parser(
        "meta",
        help="task instruction and bookkeeping (no object name -- a VLM does not get it either)",
    )

    sub.add_parser(
        "state", help="end-effector pose / gripper width / step count. Never includes the oracle"
    )

    p = sub.add_parser(
        "nudge",
        help="relative displacement (m, world frame). Small correction: keeps the pose the policy chose and only offsets it",
    )
    p.add_argument("--dxyz", nargs=3, type=float, required=True)
    p.add_argument(
        "--gripper",
        default=command_default("tools.model.nudge", "gripper"),
        help="hold | open | close | number",
    )

    p = sub.add_parser(
        "render", help="three-camera RGB (512) + primary-camera depth + camera parameters"
    )
    p.add_argument("--out-dir", default=command_default("tools.model.render", "out_dir"))

    p = sub.add_parser("unproject", help="pixel -> world coordinates")
    p.add_argument("--row", type=int, required=True)
    p.add_argument("--col", type=int, required=True)
    p.add_argument(
        "--camera",
        default=command_default("tools.model.unproject", "camera"),
        choices=["primary", "secondary", "wrist"],
    )

    p = sub.add_parser(
        "move-to",
        help="OSC servo to world coordinates. At most 5 cm per call; relaxed to 60 cm (retracing the path) when the target is "
        "within 8 cm of any point in state's visited_points / grasp_attempts",
    )
    p.add_argument("--xyz", nargs=3, type=float, required=True)
    p.add_argument(
        "--gripper",
        default=command_default("tools.model.move-to", "gripper"),
        help="hold | open | close | number",
    )

    sub.add_parser(
        "reset",
        help="return to the state at the start of this intervention and reissue an action budget. At most 5 times per episode",
    )

    p = sub.add_parser("lift", help="raise/lower along world z")
    p.add_argument("--dz", type=float, required=True)
    p.add_argument("--gripper", default=command_default("tools.model.lift", "gripper"))

    p = sub.add_parser(
        "rotate",
        help="wrist rotation (axis-angle, radians). At most 0.35 rad (about 20 deg) per call, clipped by the server",
    )
    p.add_argument("--drot", nargs=3, type=float, required=True, metavar=("RX", "RY", "RZ"))
    p.add_argument(
        "--gripper",
        default=command_default("tools.model.rotate", "gripper"),
        help="hold | open | close | number",
    )

    p = sub.add_parser("gripper", help="open/close")
    p.add_argument("action", choices=["open", "close"])

    p = sub.add_parser(
        "exec-plan",
        help="hand a plan of <=8 primitives to the server for sequential execution. Stops and returns at a checkpoint or an anomaly",
    )
    p.add_argument("--plan-file", required=True, help="JSON file: array of steps")
    p.add_argument(
        "--frames-dir",
        default=None,
        help="save the three-camera images from the stopping moment here",
    )

    p = sub.add_parser(
        "cosmos",
        help="run Cosmos closed-loop from the current state. prompt/seed/candidate count are set by the service, not by your parameters",
    )
    p.add_argument(
        "--num-chunks", type=int, default=command_default("tools.model.cosmos", "num_chunks")
    )
    p.add_argument("--out-dir", default=command_default("tools.model.cosmos", "out_dir"))

    a = ap.parse_args(argv)
    E = a.endpoint

    if a.cmd == "meta":
        emit(_model_call(E, "env_meta"))
    elif a.cmd == "state":
        # No arguments. Masking happens on the server, not by dropping fields here -- no flag can lift it
        emit(_model_call(E, "read_state"))
    elif a.cmd == "nudge":
        g = {"open": -1.0, "close": 1.0}.get(a.gripper, a.gripper)
        emit(_model_call(E, "nudge", dxyz=list(a.dxyz), gripper=g))
    elif a.cmd == "render":
        out = Path(a.out_dir)
        out.mkdir(parents=True, exist_ok=True)
        r = _model_call(E, "render")
        paths = {}
        for cam, img in (r.get("rgb") or {}).items():
            fp = out / f"{cam}.png"
            write_png(fp, img)
            paths[cam] = str(fp.resolve())
        summary = {
            "images": paths,
            "cameras": list((r.get("cameras") or {}).keys()),
            "size": r.get("size"),
        }
        depth = r.get("depth")
        if depth:
            flat = [v for row in depth for v in row if isinstance(v, (int, float))]
            if flat:
                summary["depth_range_m"] = [round(min(flat), 4), round(max(flat), 4)]
            # The full depth map is neither saved nor echoed: a 512x512 float array is 5 MB, a disaster to read
            # into context, and unproject is enough for localisation (it looks up depth on the server).
            summary["depth"] = "summarized; use `unproject` for 3D points"
        emit(summary)
    elif a.cmd == "unproject":
        emit(_model_call(E, "unproject", row=a.row, col=a.col, camera=a.camera))
    elif a.cmd == "move-to":
        g = {"open": -1.0, "close": 1.0}.get(a.gripper, a.gripper)
        emit(_model_call(E, "move_to", xyz=list(a.xyz), gripper=g))
    elif a.cmd == "reset":
        emit(_model_call(E, "reset_window"))
    elif a.cmd == "lift":
        g = {"open": -1.0, "close": 1.0}.get(a.gripper, a.gripper)
        emit(_model_call(E, "lift", dz=a.dz, gripper=g))
    elif a.cmd == "rotate":
        g = {"open": -1.0, "close": 1.0}.get(a.gripper, a.gripper)
        emit(_model_call(E, "rotate", drot=list(a.drot), gripper=g))
    elif a.cmd == "gripper":
        emit(_model_call(E, "gripper", action=a.action))
    elif a.cmd == "exec-plan":
        plan = json.loads(Path(a.plan_file).read_text())
        if isinstance(plan, dict):  # allow passing a judge turn's whole JSON directly
            plan = plan.get("plan") or []
        r = _model_call(E, "execute_plan", plan=plan)
        # Frames are not echoed (a few MB of arrays in context is a disaster); they are saved and only paths are reported.
        frames = r.pop("frames", None) or {}
        r.pop("cameras", None)
        if a.frames_dir and frames:
            out = Path(a.frames_dir)
            out.mkdir(parents=True, exist_ok=True)
            r.update(write_camera_strip(frames, out / "checkpoint.png"))
        emit(r)
    elif a.cmd == "cosmos":
        out = Path(a.out_dir)
        out.mkdir(parents=True, exist_ok=True)
        r = _model_call(E, "call_cosmos", num_chunks=a.num_chunks)
        # The server returns list[{camera: HxWx3}], one entry per chunk -- not a flat list of images.
        # imagined = what Cosmos expected to happen, real = what actually happened; comparing them is the basis for
        # spotting "grasped in imagination, missed in reality" -- with the privileged predicate gone, this is one of the model's
        # main ways to judge success (the other is state's gripper_width plus render before and after lift).
        paths = {}
        for key, tag in (("imagined_frames", "imagined"), ("real_frames", "real")):
            frames = r.get(key)
            if not isinstance(frames, list):
                continue
            for i, per_cam in enumerate(frames):
                if not isinstance(per_cam, dict):
                    continue
                for cam, img in per_cam.items():
                    try:
                        fp = out / f"{tag}_chunk{i}_{cam}.png"
                        write_png(fp, img)
                        paths[f"{tag}_chunk{i}_{cam}"] = str(fp.resolve())
                    except Exception as exc:
                        paths[f"{tag}_chunk{i}_{cam}"] = f"<unwritable: {exc}>"
        emit(
            {k: v for k, v in r.items() if k not in ("imagined_frames", "real_frames")}
            | {"frames": paths}
        )
