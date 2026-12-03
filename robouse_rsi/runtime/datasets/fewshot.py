#!/usr/bin/env python3
"""Mine worked examples for the judge's few-shot block from learn-seed runs.

    fewshot_build.py --family cosmos [--seed 195] [--top 3] [--out fewshot_bank]

Source: runs/runs_*_<family>/results.jsonl rows on the LEARN seed only
(seed 195, idx 10-19 -> never overlaps the seed-500 test cells). A candidate is an
episode where the control failed, the treatment succeeded, and ONE intervention ran
cleanly (no rewind, no replan, plan executed to its end) shortly before the episode
ended. Each exemplar is one episode with two decisions in it, laid out the way
GPT-Policy lays out a demonstration (time-ordered frames + per-stage text + the
numeric records):
    window A  -> verdict ok        (pass.png,  telemetry, verdict)
    window B  -> verdict intervene (fault.png, telemetry, verdict+plan, execution log)
    window B+1 -> what it looked like after the hand-back (after.png)

Writes <out>/<family>/<task>/<rank>_<cell>/{pass,fault,after}.png, raw.json and
exemplar.txt. exemplar.txt uses [[IMAGE:<abs path>]] markers; gpt6_call.py /
qwen_call.py interleave them. notes.txt (the rewritten, number-free commentary) is
produced by fewshot_annotate.py and is REQUIRED before fewshot_select.py serves the
exemplar, so nothing unscreened reaches a prompt.
"""

import glob
import json
import os
import re
import shutil
from pathlib import Path

from robouse_rsi.context.assembly.examples import pass_example_text, repair_example_text
from robouse_rsi.utils.paths import PROJECT_ROOT

GOOD_STOPS = {
    "checkpoint",
    "plan_complete",
    "done",
    "complete",
    "completed",
    "policy_done",
    "end",
    "finished",
    "",
}


def jload(path, default=None):
    try:
        with open(path, encoding="utf-8", errors="replace") as stream:
            return json.load(stream)
    except Exception:
        return default


def verdict_of(cell_dir, window):
    saved_verdict = jload(f"{cell_dir}/verdict_w{window}.json")
    if isinstance(saved_verdict, dict) and saved_verdict.get("verdict"):
        return saved_verdict
    judge_response = jload(f"{cell_dir}/judge_w{window}.json", {})
    verdict_match = re.search(r"\{.*\}", str(judge_response.get("result", "")), re.S)
    try:
        return json.loads(verdict_match.group(0)) if verdict_match else None
    except Exception:
        return None


def exec_log(cell_dir, window):
    """Compact execution log of the first attempt in a window."""
    rows = []
    last_stop = ""
    files = sorted(
        glob.glob(f"{cell_dir}/exec_w{window}_a1_r*.json"),
        key=lambda p: int(re.search(r"_r(\d+)\.json", p).group(1)),
    )
    for round_path in files:
        execution_round = jload(round_path, {})
        for operation in execution_round.get("executed", []):
            details = [operation.get("op", "?")]
            if operation.get("state"):
                details.append(str(operation["state"]))
            if operation.get("moved_cm") is not None:
                details.append(f"moved {operation['moved_cm']} cm")
            if operation.get("width_mm") is not None:
                details.append(f"aperture {operation['width_mm']} mm")
            if operation.get("servo_ok") is False:
                details.append("servo did not converge")
            rows.append("  - " + ", ".join(details))
        last_stop = str(execution_round.get("stop_reason", ""))
        rows.append(f"  stop: {last_stop or 'plan finished'}")
    return rows, last_stop, len(files)


def trim_tel(path, keep=8):
    try:
        lines = Path(path).read_text(encoding="utf-8", errors="replace").splitlines()
    except Exception:
        return ""
    kept_lines = []
    for telemetry_line in lines:
        if telemetry_line.startswith("  A move-to whose") or telemetry_line.startswith(
            "  visited_points"
        ):
            continue
        if telemetry_line.startswith("Policy steps used"):
            continue
        kept_lines.append(telemetry_line)
    # keep only the newest `keep` chunk rows
    chunk_line_indices = [
        i
        for i, telemetry_line in enumerate(kept_lines)
        if re.match(r"^\d+\s+\d+-\d+", telemetry_line)
    ]
    for i in chunk_line_indices[:-keep]:
        kept_lines[i] = None
    return "\n".join(line for line in kept_lines if line is not None)


def extra_frames(cell_dir, destination, events, used_windows, w_fault=None):
    """More key frames around the core stages (GPT-Policy uses 6-16 per demonstration):
    episode start, the window just before the fault, each repair checkpoint, episode end.
    Returns {slot: text} with [[IMAGE:]] markers; pictures are copied to destination."""
    os.makedirs(destination, exist_ok=True)
    frame_markers = {}

    def put(slot, src, name, caption):
        if src and os.path.exists(src):
            shutil.copyfile(src, f"{destination}/{name}")
            frame_markers[slot] = (
                frame_markers.get(slot, "") + f"{caption}\n[[IMAGE:{destination}/{name}]]\n"
            )

    window_numbers = sorted(event["window"] for event in events)
    if window_numbers and window_numbers[0] not in used_windows:
        put(
            "start",
            f"{cell_dir}/w{window_numbers[0]}/wam_montage.png",
            "start.png",
            "[Context] The first window of that episode (the policy starting the task):",
        )
    if w_fault:
        if w_fault - 1 not in used_windows and w_fault - 1 >= 1:
            put(
                "before",
                f"{cell_dir}/w{w_fault - 1}/wam_montage.png",
                "before.png",
                "[Context] The window just before the fault:",
            )
        checkpoints = sorted(
            glob.glob(f"{cell_dir}/act{w_fault}/a1r*/checkpoint.png"),
            key=lambda p: int(re.search(r"a1r(\d+)", p).group(1)),
        )
        for i, checkpoint_path in enumerate(checkpoints[:3]):
            put(
                "ckpt",
                checkpoint_path,
                f"ckpt{i}.png",
                f"[Repair checkpoint {i + 1}] What the monitor was shown when plan segment {i + 1} stopped "
                "(primary | secondary | wrist, native size):",
            )
    last_window = window_numbers[-1] if window_numbers else None
    for window_number in (last_window + 1, last_window) if last_window else ():
        if window_number not in used_windows and os.path.exists(
            f"{cell_dir}/w{window_number}/wam_montage.png"
        ):
            put(
                "end",
                f"{cell_dir}/w{window_number}/wam_montage.png",
                "end_ep.png",
                "[Context] The last recorded window of that episode:",
            )
            break
    return frame_markers


def _task_instruction(episode_result, cell_dir):
    instruction = episode_result.get("instruction") or ""
    if instruction:
        return instruction
    for prompt_path in sorted(glob.glob(f"{cell_dir}/p_w*.txt")):
        instruction_match = re.search(
            r"^Task instruction: (.+)$",
            Path(prompt_path).read_text(errors="replace"),
            re.M,
        )
        if instruction_match:
            return instruction_match.group(1).strip()
    return ""


def candidates(family, seed):
    for results_path in glob.glob(f"{PROJECT_ROOT}/runs/runs_*_{family}/results.jsonl"):
        run = os.path.basename(os.path.dirname(results_path))
        for line in open(results_path, encoding="utf-8", errors="replace"):
            try:
                episode_result = json.loads(line)
            except Exception:
                continue
            if episode_result.get("seed") != seed or not episode_result.get("treatment_success"):
                continue
            if episode_result.get("control_success") is not False:
                continue
            events = episode_result.get("events") or []
            interventions = [event for event in events if event.get("judge") == "intervene"]
            if not 1 <= len(interventions) <= 2:
                continue
            # The last repair is the one the episode finished on.
            last_intervention = interventions[-1]
            if (last_intervention.get("resets") or 0) > 0 or (
                last_intervention.get("attempts") or 1
            ) > 1:
                continue
            repair_window = last_intervention["window"]
            cell_dir = f"{PROJECT_ROOT}/runs/{run}/lane{episode_result.get('lane')}/{episode_result['cell']}"
            if not os.path.isdir(cell_dir):
                continue
            first_repair_window = interventions[0]["window"]
            approved_windows = [
                event["window"]
                for event in events
                if event.get("judge") == "ok" and event["window"] < first_repair_window
            ]
            screened_windows = [
                event["window"]
                for event in events
                if event.get("judge") == "screened" and event["window"] < first_repair_window
            ]
            if not (approved_windows or screened_windows):
                continue
            pass_was_judged = bool(approved_windows)
            pass_window = max(approved_windows) if approved_windows else max(screened_windows)
            image_paths = [
                f"{cell_dir}/w{pass_window}/wam_montage.png",
                f"{cell_dir}/w{repair_window}/wam_montage.png",
            ]
            if not all(os.path.exists(image_path) for image_path in image_paths):
                continue
            after_image = f"{cell_dir}/w{repair_window + 1}/wam_montage.png"
            image_paths.append(after_image if os.path.exists(after_image) else "")
            execution_log, stop_reason, segment_count = exec_log(cell_dir, repair_window)
            if stop_reason not in GOOD_STOPS and "checkpoint" not in stop_reason:
                continue
            windows_after_repair = len(
                [event for event in events if event["window"] > repair_window]
            )
            pass_verdict = (
                verdict_of(cell_dir, pass_window)
                if pass_was_judged
                else {"verdict": "ok", "diagnosis": "{DIAG_PASS}", "plan": []}
            )
            repair_verdict = verdict_of(cell_dir, repair_window)
            if not (pass_verdict and repair_verdict and repair_verdict.get("plan")):
                continue
            uses_pixel = "pixel" in json.dumps(repair_verdict["plan"])
            engine = "gpt" if re.search(r"gpt|api|astra|^runs_g", run) else "other"
            score = (
                (windows_after_repair <= 3) * 4
                + uses_pixel * 2
                + (engine == "gpt") * 2
                + (segment_count <= 2)
                + pass_was_judged * 2
                + (len(interventions) == 1) * 2
                + bool(image_paths[2])
            )
            instruction = _task_instruction(episode_result, cell_dir)
            episode_result["instruction"] = instruction
            yield {
                "score": score,
                "run": run,
                "cell": episode_result["cell"],
                "task": episode_result["task"],
                "cd": cell_dir,
                "wa": pass_window,
                "wb": repair_window,
                "windows_after": windows_after_repair,
                "instruction": episode_result.get("instruction", ""),
                "va": pass_verdict,
                "vb": repair_verdict,
                "log": execution_log,
                "imgs": image_paths,
                "window_chunks": episode_result.get("window_chunks"),
                "ev": events,
            }


def write_exemplar(candidate, destination):
    os.makedirs(destination, exist_ok=True)
    names = ["pass.png", "fault.png", "after.png"]
    for src, filename in zip(candidate["imgs"], names):
        if src:
            shutil.copyfile(src, f"{destination}/{filename}")
    has_after = bool(candidate["imgs"][2])
    used = {candidate["wa"], candidate["wb"]} | ({candidate["wb"] + 1} if has_after else set())
    frame_markers = extra_frames(
        candidate["cd"], destination, candidate["ev"], used, w_fault=candidate["wb"]
    )
    pass_telemetry = trim_tel(f"{candidate['cd']}/w{candidate['wa']}/telemetry.txt")
    fault_telemetry = trim_tel(f"{candidate['cd']}/w{candidate['wb']}/telemetry.txt")
    body = repair_example_text(
        candidate, destination, frame_markers, pass_telemetry, fault_telemetry, has_after=has_after
    )
    Path(destination, "exemplar.txt").write_text(body, encoding="utf-8")
    meta = {
        key: candidate[key]
        for key in (
            "score",
            "run",
            "cell",
            "task",
            "wa",
            "wb",
            "windows_after",
            "instruction",
            "window_chunks",
        )
    }
    Path(destination, "raw.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1))


def pass_candidates(family, seed):
    """Episodes the policy finished on its own: no intervention, yet the screener flagged
    windows and the judge looked and (rightly) passed them. These teach the normal case."""
    for results_path in glob.glob(f"{PROJECT_ROOT}/runs/runs_*_{family}/results.jsonl"):
        run = os.path.basename(os.path.dirname(results_path))
        for line in open(results_path, encoding="utf-8", errors="replace"):
            try:
                episode_result = json.loads(line)
            except Exception:
                continue
            if episode_result.get("seed") != seed or not episode_result.get("treatment_success"):
                continue
            events = episode_result.get("events") or []
            if any(event.get("judge") not in ("ok", "screened") for event in events):
                continue
            approved_windows = [event["window"] for event in events if event.get("judge") == "ok"]
            if len(approved_windows) < 2:
                continue
            cell_dir = f"{PROJECT_ROOT}/runs/{run}/lane{episode_result.get('lane')}/{episode_result['cell']}"
            first_pass_window, last_pass_window = approved_windows[0], approved_windows[-1]
            last_window = max(event["window"] for event in events)
            image_paths = [
                f"{cell_dir}/w{first_pass_window}/wam_montage.png",
                f"{cell_dir}/w{last_pass_window}/wam_montage.png",
            ]
            if not all(os.path.exists(image_path) for image_path in image_paths):
                continue
            end_image = ""
            for window_number in (last_window + 1, last_window):
                if window_number > last_pass_window and os.path.exists(
                    f"{cell_dir}/w{window_number}/wam_montage.png"
                ):
                    end_image = f"{cell_dir}/w{window_number}/wam_montage.png"
                    break
            image_paths.append(end_image)
            first_verdict, last_verdict = (
                verdict_of(cell_dir, first_pass_window),
                verdict_of(cell_dir, last_pass_window),
            )
            if not (
                first_verdict
                and last_verdict
                and first_verdict.get("verdict") == "ok"
                and last_verdict.get("verdict") == "ok"
            ):
                continue
            instruction = _task_instruction(episode_result, cell_dir)
            engine = "gpt" if re.search(r"gpt|api|astra|^runs_g", run) else "other"
            score = (
                (engine == "gpt") * 2
                + bool(end_image) * 2
                + min(len(approved_windows), 4)
                + (episode_result.get("control_success") is True)
            )
            yield {
                "score": score,
                "run": run,
                "cell": episode_result["cell"],
                "task": episode_result["task"],
                "cd": cell_dir,
                "wa": first_pass_window,
                "wb": last_pass_window,
                "windows_after": last_window - last_pass_window,
                "instruction": instruction,
                "va": first_verdict,
                "vb": last_verdict,
                "imgs": image_paths,
                "window_chunks": episode_result.get("window_chunks"),
                "ev": events,
            }


def write_pass(candidate, destination):
    os.makedirs(destination, exist_ok=True)
    for src, filename in zip(candidate["imgs"], ["pass.png", "pass2.png", "end.png"]):
        if src:
            shutil.copyfile(src, f"{destination}/{filename}")
    frame_markers = extra_frames(
        candidate["cd"],
        destination,
        candidate["ev"],
        {candidate["wa"], candidate["wb"]} | set(range(candidate["wb"], 10**6)),
    )
    middle_caption = ""
    middle_window = (candidate["wa"] + candidate["wb"]) // 2
    if candidate["wa"] < middle_window < candidate["wb"] and os.path.exists(
        f"{candidate['cd']}/w{middle_window}/wam_montage.png"
    ):
        shutil.copyfile(
            f"{candidate['cd']}/w{middle_window}/wam_montage.png", f"{destination}/mid.png"
        )
        middle_caption = f"[Context] A window in between (not flagged, the policy working on):\n[[IMAGE:{destination}/mid.png]]\n\n"
    body = pass_example_text(
        candidate,
        destination,
        frame_markers,
        middle_caption,
        trim_tel(f"{candidate['cd']}/w{candidate['wa']}/telemetry.txt"),
        trim_tel(f"{candidate['cd']}/w{candidate['wb']}/telemetry.txt"),
    )
    Path(destination, "exemplar.txt").write_text(body, encoding="utf-8")
    meta = {
        key: candidate[key]
        for key in (
            "score",
            "run",
            "cell",
            "task",
            "wa",
            "wb",
            "windows_after",
            "instruction",
            "window_chunks",
        )
    }
    meta["kind"] = "pass"
    Path(destination, "raw.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1))


def run_from_options(options):
    assert options.seed < 400, (
        "exemplars must come from the learn seed, never the seed-500 test set"
    )
    repairs_by_task = {}
    for candidate in candidates(options.family, options.seed):
        repairs_by_task.setdefault(candidate["task"], []).append(candidate)
    for task, task_candidates in sorted(repairs_by_task.items()):
        task_candidates.sort(
            key=lambda candidate: (-candidate["score"], candidate["windows_after"])
        )
        seen_cells, rank = set(), 0
        for candidate in task_candidates:
            if candidate["cell"] in seen_cells:
                continue
            seen_cells.add(candidate["cell"])
            rank += 1
            write_exemplar(
                candidate, f"{options.out}/{options.family}/{task}/{rank}_{candidate['cell']}"
            )
            if rank >= options.top:
                break
        print(
            f"{task}: {len(task_candidates)} candidate(s), wrote {rank}; best score {task_candidates[0]['score']} "
            f"({task_candidates[0]['run']} {task_candidates[0]['cell']} w{task_candidates[0]['wb']} +{task_candidates[0]['windows_after']}w)"
        )
    print(f"{len(repairs_by_task)} task(s) covered for {options.family} (repair exemplars)")
    passes_by_task = {}
    for candidate in pass_candidates(options.family, options.seed):
        passes_by_task.setdefault(candidate["task"], []).append(candidate)
    for task, task_candidates in sorted(passes_by_task.items()):
        task_candidates.sort(key=lambda candidate: -candidate["score"])
        seen_cells, rank = set(), 0
        for candidate in task_candidates:
            if candidate["cell"] in seen_cells:
                continue
            seen_cells.add(candidate["cell"])
            rank += 1
            write_pass(
                candidate, f"{options.out}/{options.family}/{task}/p{rank}_{candidate['cell']}"
            )
            if rank >= options.top_pass:
                break
        print(f"{task}: {len(task_candidates)} pass candidate(s), wrote {rank}")
    print(
        f"{len(passes_by_task)} task(s) covered for {options.family} (policy-succeeded exemplars)"
    )
