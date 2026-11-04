"""Static comparison of saved Spotter supervision evidence; never starts services."""

from __future__ import annotations

import hashlib
import io
import json
import os
import re
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote

UNSCORED_STATUSES = {
    "failed", "error", "blocked", "infrastructure_error", "interrupted",
    "waiting_for_service", "pending", "running", "skipped", "unavailable",
    "protocol_invalid",
}


def _json(path, warnings, *, required=False):
    if not path.is_file():
        if required:
            warnings.append(f"Missing artifact: {path.name}")
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (ValueError, OSError) as exc:
        warnings.append(f"Unreadable artifact {path.name}: {exc}")
        return None


def _redact(value):
    """Do not copy connection credentials from run configuration into HTML."""
    if isinstance(value, dict):
        return {
            key: "[redacted]"
            if any(word in key.lower() for word in ("api_key", "password", "secret", "token_file"))
            or key.lower() in {"authorization", "token", "access_token", "api_token"}
            else _redact(item)
            for key, item in value.items()
        }
    if isinstance(value, list):
        return [_redact(item) for item in value]
    return value


def _url(path, root, output_parent):
    if not path.is_file() or not path.resolve().is_relative_to(root):
        return None
    return quote(os.path.relpath(path, output_parent), safe="/")


def _call_image_url(path, root, output_parent, *, bank, warnings, cache):
    """Publish only verified image attachments from the configured example bank."""
    direct = _url(path, root, output_parent)
    if direct:
        return direct
    source = path.resolve()
    if source in cache:
        return cache[source]
    cache[source] = None
    if bank is None or not source.is_relative_to(bank) or not source.is_file():
        return None
    try:
        from PIL import Image

        if source.stat().st_size > 32 * 1024 * 1024:
            raise ValueError("example image exceeds 32 MiB")
        content = source.read_bytes()
        with Image.open(io.BytesIO(content)) as image:
            suffix = {"PNG": ".png", "JPEG": ".jpg", "WEBP": ".webp"}.get(image.format)
            if suffix is None:
                raise ValueError("unsupported example image format")
            image.verify()
        assets = output_parent / "assets/fewshot"
        if not assets.resolve().is_relative_to(output_parent.resolve()):
            raise ValueError("example asset directory escapes the dashboard")
        assets.mkdir(parents=True, exist_ok=True)
        destination = assets / (hashlib.sha256(content).hexdigest() + suffix)
        if destination.is_symlink():
            raise ValueError("example asset destination is a symlink")
        if not destination.is_file() or destination.read_bytes() != content:
            with tempfile.NamedTemporaryFile(dir=assets, prefix=".image-", delete=False) as stream:
                temporary = Path(stream.name)
                stream.write(content)
            try:
                temporary.replace(destination)
            finally:
                temporary.unlink(missing_ok=True)
        cache[source] = quote(os.path.relpath(destination, output_parent), safe="/")
    except (OSError, ValueError) as exc:
        warnings.append(f"Cannot publish example image {source.name}: {exc}")
    return cache[source]


def _native_condition(entry, directory, output_parent):
    warnings = []
    root = directory.resolve()
    evidence = directory / "trajectory/supervision"
    result = _json(evidence / "result.json", warnings) or {}
    run = _json(directory / "run.json", warnings) or {}
    events = []
    events_path = evidence / "events.jsonl"
    if events_path.is_file():
        for line_number, line in enumerate(events_path.read_text(encoding="utf-8").splitlines(), 1):
            if not line.strip():
                continue
            try:
                value = json.loads(line)
                if not isinstance(value, dict):
                    raise ValueError("expected an event object")
                events.append(value)
            except ValueError as exc:
                warnings.append(f"events.jsonl:{line_number}: {exc}")
    frames = []
    for path in sorted((evidence / "observations").glob("*.json")):
        observation = _json(path, warnings)
        if not isinstance(observation, dict):
            continue
        # Prefer adjacent artifacts so copied runs remain portable even when
        # their recorded image names contain the original absolute location.
        candidates = [path.with_suffix(".jpg"), path.with_suffix(".png")]
        if observation.get("image"):
            saved = Path(observation["image"])
            candidates += [saved if saved.is_absolute() else directory / saved]
        url = next((link for item in candidates if (link := _url(item, root, output_parent))), None)
        if url is None:
            warnings.append(f"Observation step {observation.get('step')} has no local image")
        frames.append({**observation, "image": url})
    frames.sort(key=lambda frame: frame.get("step", 0))
    calls = []
    for path in sorted(evidence.glob("[0-9]*-*")):
        if not path.is_dir():
            continue
        call = _json(path / "call.json", warnings) or {}
        prompt_path = path / "prompt.txt"
        output = _json(path / "output.json", warnings)
        images = []
        for name in call.get("images", []):
            image = Path(name)
            candidates = [image if image.is_absolute() else directory / image]
            candidates += [evidence / "observations" / image.name]
            url = next((link for item in candidates if (link := _url(item, root, output_parent))), None)
            images.append({"name": image.name, "url": url})
        calls.append({
            "directory": path.name,
            "role": call.get("role", path.name.split("-", 1)[-1]),
            "metadata": _redact(call),
            "prompt": prompt_path.read_text(encoding="utf-8") if prompt_path.is_file() else None,
            "output": output,
            "images": images,
            "complete": bool(call) and output is not None,
        })
    # These are completion events emitted immediately after the corresponding
    # sequential role calls. Incomplete calls remain visible in the call picker.
    available = {role: [i for i, call in enumerate(calls) if call["role"] == role]
                 for role in ("screen", "judge")}
    windows = {event.get("window"): event.get("end")
               for event in events if event.get("event") == "policy_window"}
    for event in events:
        event["display_step"] = event.get("step", event.get("end"))
        if event.get("event") == "screen":
            event["display_step"] = windows.get(event.get("screened_window"))
        role = {"screen": "screen", "judgment": "judge", "verification": "judge"}.get(
            event.get("event")
        )
        if role and available[role]:
            event["call_index"] = available[role].pop(0)
    videos = []
    for path in sorted((directory / "trajectory").rglob("*.mp4")):
        url = _url(path, root, output_parent)
        if url:
            videos.append({"name": path.name, "url": url})
    status = entry.get("status", "unknown")
    success = result.get("success")
    # Simulator error finalizers can leave a success flag on the environment.
    # Neither that flag nor a manifest label is sufficient to claim success.
    if (result.get("termination") == "infrastructure_error" or result.get("terminal") is not True
            or status in UNSCORED_STATUSES):
        success = None
    if not isinstance(success, bool):
        success = None
    if status in {"completed", "success", "failed"} and not result:
        warnings.append("Manifest reports a finished run but no readable result.json exists")
    if not frames:
        warnings.append("No saved observation frames")
    return {
        **_redact(entry),
        "status": status,
        "result": result,
        "success": success,
        "run": _redact(run),
        "frames": frames,
        "events": events,
        "calls": calls,
        "videos": videos,
        "warnings": warnings,
    }


def _rows(path, warnings):
    if not path.is_file():
        return []
    rows = []
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            value = json.loads(line)
            if not isinstance(value, dict):
                raise ValueError("expected an object")
            rows.append(value)
        except ValueError as exc:
            warnings.append(f"{path.name}:{number}: {exc}")
    return rows


def _natural(path):
    return [int(part) if part.isdigit() else part for part in re.split(r"(\d+)", str(path))]


def _shell_condition(entry, directory, output_parent):
    """Read the original window driver without mixing control or other episodes."""
    warnings, frames, events, calls, windows = [], [], [], [], {}
    rows = _rows(directory / "results.jsonl", warnings)
    matches = [row for row in rows if all(
        entry.get(key) is None or row.get(key) == entry[key] for key in ("task", "seed", "episode")
    )]
    if len(matches) > 1:
        raise ValueError(f"Condition {entry['name']} matches multiple results; select task/seed/episode")
    raw_result = matches[0] if matches else {}
    cell_name = raw_result.get("cell")
    if cell_name:
        cells = list(directory.glob(f"lane*/{cell_name}"))
    elif entry.get("task") is not None and entry.get("seed") is not None:
        cells = list(directory.glob(
            f"lane*/jd-{entry['task']}_s{entry['seed']}_ep{entry.get('episode', 0)}"
        ))
    else:
        cells = list(directory.glob("lane*/jd-*"))
    if len(cells) > 1:
        raise ValueError(f"Condition {entry['name']} matches multiple episode folders")
    cell = cells[0] if cells else directory / "__missing_episode__"
    root = directory.resolve()
    window_summaries = {item.get("window"): item for item in raw_result.get("events", [])}
    bank_value = entry.get("config", {}).get("environment", {}).get("FEWSHOT_BANK")
    bank = Path(bank_value).expanduser().resolve() if bank_value else None
    image_cache = {}

    def add_call(path, prompt_path, role, *, images=(), output=None):
        # Sidecar metadata is evidence for a call, never an additional call.
        if path.name.endswith(".call.json"):
            return None
        record = _json(path, warnings) or {}
        metadata = _json(path.with_suffix(".call.json"), warnings) or {}
        transmitted = path.with_suffix(".prompt.txt")
        actual_prompt = transmitted if transmitted.is_file() else prompt_path
        if not record and not metadata and not actual_prompt.is_file():
            return None
        driver_output = output
        if "result" in record or output is None:
            output = record.get("result", record)
            if isinstance(output, str):
                try:
                    output = json.loads(output)
                except ValueError:
                    pass
        index = len(calls)
        try:
            prompt = actual_prompt.read_text(encoding="utf-8", errors="replace") if actual_prompt.is_file() else None
        except OSError as exc:
            warnings.append(f"Unreadable artifact {actual_prompt.name}: {exc}")
            prompt = None
        if isinstance(metadata.get("images"), list):
            image_names = metadata["images"]
            images = [Path(name) if Path(name).is_absolute() else path.parent / name
                      for name in image_names if isinstance(name, str) and not name.startswith("data:")]
        else:
            # A transport prompt is saved before Codex starts; call.json arrives
            # only after completion. Its attachment labels keep live calls visible.
            fallback_images = list(images)
            images = [] if transmitted.is_file() else fallback_images
            pattern = (r"\[\[IMAGE:([^\]]+)\]\]|"
                       r"\(example picture, open it:\s*([^\n]+?)\)|"
                       r"\[Attached example image \d+: ([^\]\n]+)\]")
            for match in re.finditer(pattern, prompt or ""):
                image = Path(next(value for value in match.groups() if value is not None))
                images.append(image if image.is_absolute() else path.parent / image)
            if transmitted.is_file() and "Current observation: attached image " in (prompt or ""):
                images.extend(fallback_images)
        images = list(dict.fromkeys(images))
        call_metadata = {key: value for key, value in record.items() if key != "result"}
        call_metadata.update(metadata)
        if driver_output is not None:
            call_metadata["driver_output"] = driver_output
        calls.append({
            "directory": path.name,
            "role": role,
            "metadata": _redact(call_metadata),
            "prompt": prompt,
            "output": output,
            "complete": bool(record) and not record.get("error")
                        and metadata.get("status", "completed") == "completed",
            "images": [{"name": image.name, "url": _call_image_url(
                            image, root, output_parent, bank=bank, warnings=warnings, cache=image_cache)}
                       for image in images],
        })
        return index

    # Filenames contain measured simulator timesteps; retain every saved camera
    # at that timestep. No interpolation and no generated placeholder frames.
    for path in sorted(cell.rglob("*.png"), key=_natural):
        relative = path.relative_to(cell)
        if "ctrl" in relative.parts or "_truth" in relative.parts:
            continue
        match = re.search(r"_c\d+_t(\d+)_(.+)\.png$", path.name)
        if not match:
            continue
        step, camera = int(match[1]), match[2]
        window_match = re.search(r"(?:^|/)w(\d+)(?:/|$)", str(relative))
        window = int(window_match[1]) if window_match else None
        key = (str(path.parent), step)
        frame = next((item for item in frames if item.get("_key") == key), None)
        if frame is None:
            frame = {"_key": key, "step": step, "window": window, "cameras": {}}
            frames.append(frame)
        url = _url(path, root, output_parent)
        if url:
            frame["cameras"][camera] = url
    for frame in frames:
        frame.pop("_key")
        cameras = frame["cameras"]
        frame["image"] = cameras.get("primary") or next(iter(cameras.values()), None)
    for path in sorted(cell.glob("w[0-9]*"), key=_natural):
        if not path.is_dir() or not re.fullmatch(r"w\d+", path.name):
            continue
        number = int(path.name[1:])
        telemetry_path = path / "telemetry.txt"
        telemetry = telemetry_path.read_text(encoding="utf-8") if telemetry_path.is_file() else None
        steps = [f["step"] for f in frames if f.get("window") == number]
        recorded = re.search(r"Policy steps used so far:\s*(\d+) of (\d+)", telemetry or "")
        step = int(recorded[1]) if recorded else max(steps, default=None)
        montage = path / "wam_montage.png"
        windows[number] = {"telemetry": telemetry, "montage": _url(montage, root, output_parent),
                           "step": step, "budget": int(recorded[2]) if recorded else None}
        if not steps and montage.is_file():
            frames.append({"step": step, "window": number, "image": _url(montage, root, output_parent),
                           "kind": "window_montage"})
        events.append({"event": "policy_window", "window": number, "display_step": step,
                       "saved_frame_steps": steps, "driver_summary": window_summaries.get(number)})
        screen_path = cell / f"screen_w{number}.json"
        screen = _json(screen_path, warnings)
        screen_attempts = []
        for attempt_dir in sorted((cell / f"screen_w{number}_codex").glob("attempt-*")):
            metadata = _json(attempt_dir / "call.json", warnings) or {}
            output = _json(attempt_dir / "output.json", warnings)
            prompt_path = attempt_dir / "prompt.txt"
            if not metadata and not prompt_path.is_file():
                continue
            index = len(calls)
            screen_attempts.append(index)
            images = sorted(attempt_dir.glob("image-*"))
            calls.append({
                "directory": f"screen_w{number}_codex/{attempt_dir.name}",
                "role": "screen",
                "metadata": _redact({key: value for key, value in metadata.items() if key != "images"}),
                "prompt": prompt_path.read_text(encoding="utf-8") if prompt_path.is_file() else None,
                "output": output,
                "complete": bool(metadata) and output is not None,
                "images": [{"name": image.name, "url": _url(image, root, output_parent)}
                           for image in images],
            })
        if screen:
            call_index = screen_attempts[-1] if screen_attempts else add_call(
                screen_path, cell / "__screen_prompt_not_saved__", "screen", images=[montage]
            )
            events.append({**screen, "event": "screen", "window": number, "display_step": step,
                           "reason": screen.get("why"), "call_index": call_index})
        verdict = _json(cell / f"verdict_w{number}.json", warnings)
        call_index = add_call(cell / f"judge_w{number}.json", cell / f"p_w{number}.txt",
                              "judge", images=[montage], output=verdict)
        if call_index is not None:
            events.append({**(verdict or {}), "event": "judgment", "window": number,
                           "display_step": step, "reason": (verdict or {}).get("diagnosis"),
                           "call_index": call_index})
        for execution_path in sorted(cell.glob(f"exec_w{number}_a*_r*.json"), key=_natural):
            match = re.fullmatch(r"exec_w\d+_a(\d+)_r(\d+)\.json", execution_path.name)
            if not match:
                continue
            attempt, round_number = match[1], match[2]
            execution = _json(execution_path, warnings) or {}
            repair_step = (execution.get("state") or {}).get("step_count")
            image = cell / f"act{number}/a{attempt}r{round_number}/checkpoint.png"
            if image.is_file():
                frames.append({"step": repair_step, "window": number, "kind": "repair_checkpoint",
                               "image": _url(image, root, output_parent), "execution": execution})
            events.append({"event": "repair", "window": number, "display_step": repair_step,
                           "reason": execution.get("stop_reason"), "execution": execution,
                           "plan": _json(cell / f"plan_w{number}_a{attempt}_r{round_number}.json", warnings)})
            repair_index = add_call(cell / f"act_w{number}_a{attempt}_r{round_number}.json",
                                    cell / f"p_exec_w{number}_a{attempt}_r{round_number}.txt",
                                    "judge", images=[image])
            if repair_index is not None:
                events.append({"event": "verification", "window": number,
                               "display_step": repair_step, "call_index": repair_index})
        for kind in ("repeat", "push", "replan"):
            for output_path in sorted(cell.glob(f"{kind}_w{number}*.json"), key=_natural):
                if not re.match(rf"{kind}_w{number}(?:_|\.)", output_path.name):
                    continue
                index = add_call(output_path, cell / f"p_{output_path.stem}.txt", "judge",
                                 images=[montage])
                if index is not None:
                    events.append({"event": "additional_review", "window": number,
                                   "display_step": None, "call_index": index,
                                   "reason": kind + "; exact step not recorded"})
    # Preserve the original ordering for an unmeasured checkpoint rather than
    # inventing a control timestep. Known frames are sorted by recorded step.
    frames.sort(key=lambda frame: (frame.get("step") is None, frame.get("step") or 0))
    last_step = max((frame["step"] for frame in frames if frame.get("step") is not None), default=None)
    success = raw_result.get("treatment_success")
    if not isinstance(success, bool) or entry.get("status") in UNSCORED_STATUSES:
        success = None
    if not raw_result:
        warnings.append("No completed treatment row in results.jsonl; no task outcome claimed")
    if not frames:
        warnings.append("No saved observation frames")
    config = entry.get("config", {})
    result = {
        "success": success,
        "steps": last_step,
        "steps_source": "last_recorded_control_step",
        "windows": len(windows),
        "review_calls": sum(call["complete"] for call in calls),
        "recorded_call_attempts": len(calls),
        "screen_calls": sum(call["complete"] for call in calls if call["role"] == "screen"),
        "judge_calls": raw_result.get("judge_calls"),
        "interventions": raw_result.get("interventions"),
        "supervision": {"recorded_window_chunks": raw_result.get("window_chunks"),
                        "recorded_control_step_budget": next((w["budget"] for w in windows.values()
                                                              if w["budget"] is not None), None),
                        "configured": config},
        "driver_result": raw_result,
    }
    return {
        **_redact(entry), "format": "spotter_shell", "status": entry.get("status", "unknown"),
        "success": success, "result": _redact(result), "run": _redact(_json(directory / "run.json", warnings) or {}),
        "frames": frames, "events": events, "calls": calls, "window_details": windows,
        "videos": [{"name": path.name, "url": url} for path in sorted(directory.rglob("*.mp4"))
                   if "ctrl" not in path.parts and (url := _url(path, root, output_parent))],
        "warnings": warnings,
    }


def _condition(entry, root, output_parent):
    directory = (root / entry.get("directory", entry["name"])).resolve()
    reader = _native_condition if (directory / "trajectory/supervision").is_dir() else _shell_condition
    return reader(entry, directory, output_parent)


def build_dashboard_data(manifest_path: Path, *, output: Path | None = None) -> dict:
    """Read an experiment manifest and its local artifacts without model calls."""
    manifest_path = Path(manifest_path).resolve()
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    entries = manifest.get("conditions")
    if not isinstance(entries, list) or not entries:
        raise ValueError("Manifest requires a nonempty conditions list")
    names = [entry.get("name") for entry in entries]
    if any(not isinstance(name, str) or not name for name in names) or len(set(names)) != len(names):
        raise ValueError("Every condition requires a unique nonempty name")
    root = manifest_path.parent
    output = Path(output).resolve() if output is not None else root / "index.html"
    return {
        "title": manifest.get("title", "Spotter · 六组单轨迹实验"),
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "metadata": _redact({key: value for key, value in manifest.items() if key != "conditions"}),
        "conditions": [_condition(entry, root, output.parent) for entry in entries],
    }


def write_dashboard(manifest_path: Path, output: Path | None = None) -> Path:
    """Write a self-contained UI whose media links remain relative to the file."""
    manifest_path = Path(manifest_path).resolve()
    output = Path(output).resolve() if output is not None else manifest_path.parent / "index.html"
    data = build_dashboard_data(manifest_path, output=output)
    # JSON inside an HTML script still obeys the HTML closing-tag grammar.
    encoded = json.dumps(data, ensure_ascii=False).replace("<", "\\u003c")
    encoded = encoded.replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(HTML.replace("__DASHBOARD_DATA__", encoded), encoding="utf-8")
    return output


HTML = r'''<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Spotter · 轨迹对比</title>
<style>
:root{color-scheme:dark;--bg:#101520;--card:#192131;--line:#303c51;--ink:#edf2fa;--muted:#a5b1c4;--blue:#8ab5ff;--good:#7bdeb0;--bad:#ff9a9f;--warn:#ebc587}
*{box-sizing:border-box}body{margin:0;font:15px/1.6 system-ui,sans-serif;background:var(--bg);color:var(--ink)}main{max-width:1540px;margin:auto;padding:30px}h1{font-size:29px;letter-spacing:-.7px;margin:0}h2{font-size:20px;margin:0 0 12px}h3{font-size:15px;margin:0 0 8px}p{margin:8px 0}.muted{color:var(--muted)}.eyebrow{color:var(--blue);font-size:12px;letter-spacing:2px}header{margin-bottom:24px}.conditions{display:grid;grid-template-columns:repeat(6,minmax(0,1fr));gap:10px;margin:20px 0}button,select{font:inherit;color:inherit;background:#253149;border:1px solid var(--line);border-radius:8px;padding:8px 12px;cursor:pointer}button:disabled{cursor:default;opacity:.45}.condition{text-align:left;background:var(--card);padding:15px;min-height:112px}.condition.active{border-color:var(--blue);box-shadow:0 0 0 1px var(--blue)}.condition strong{display:block;font-size:14px}.condition small{display:block;color:var(--muted);margin-top:8px}.tag{font-size:12px;color:var(--warn)}.good{color:var(--good)}.bad{color:var(--bad)}.metrics{display:flex;gap:10px;flex-wrap:wrap;margin:14px 0}.metric{background:var(--card);border:1px solid var(--line);border-radius:9px;padding:10px 17px;min-width:100px}.metric span{display:block;font-size:12px;color:var(--muted)}.metric b{font-size:22px}.grid{display:grid;grid-template-columns:minmax(0,1.7fr) minmax(330px,1fr);gap:16px}.panel{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:18px;min-width:0;margin-bottom:16px}.frame{width:100%;min-height:180px;aspect-ratio:1440/392;object-fit:contain;background:#0b0f17;border-radius:7px}.empty{padding:55px 20px;text-align:center;color:var(--muted);background:#101722;border:1px dashed var(--line);border-radius:8px}.controls{display:flex;gap:10px;align-items:center;margin:14px 0}.controls input{flex:1;min-width:50px;accent-color:var(--blue)}.small{font-size:12px}.notice{padding:12px 15px;border-left:3px solid var(--warn);background:#302a20;border-radius:5px;margin:12px 0;white-space:pre-wrap}pre{white-space:pre-wrap;overflow-wrap:anywhere;background:#101722;padding:13px;border-radius:7px;font:12px/1.6 ui-monospace,monospace;max-height:430px;overflow:auto;margin:8px 0}details{margin:10px 0}summary{cursor:pointer;color:var(--blue)}.event-list{max-height:540px;overflow:auto;display:grid;gap:7px}.event{text-align:left;background:#172234;padding:10px}.event.active{border-color:var(--blue)}.event small{display:block;color:var(--muted)}.event .risk{color:var(--warn)}.media-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:12px}.media-grid video,.call-images img{width:100%;border-radius:6px;background:#0b0f17}.call-images{display:grid;gap:8px}a{color:var(--blue)}label{color:var(--muted)}select{max-width:100%}.row{display:flex;align-items:center;justify-content:space-between;gap:10px}.event-summary{font-size:12px;color:var(--muted);margin:10px 0}footer{color:var(--muted);font-size:12px;margin:20px 0}#state-note:empty,#warnings:empty{display:none}@media(max-width:1050px){.conditions{grid-template-columns:repeat(3,1fr)}.grid{grid-template-columns:1fr}}@media(max-width:560px){main{padding:18px}.conditions{grid-template-columns:repeat(2,1fr)}.controls{gap:6px}.metric{min-width:80px;padding:8px 10px}}
</style></head><body><main>
<header><div class="eyebrow">OPENRSI / SPOTTER / TRAJECTORIES</div><h1 id="title"></h1><p class="muted">逐组查看保存的轨迹、监督事件与模型响应。等待或未能执行的条件单独标明。</p><p id="batch-note" class="notice" hidden></p></header>
<nav class="conditions" id="conditions" aria-label="实验条件"></nav>
<div class="row"><h2 id="condition-title"></h2><span id="condition-status" class="tag"></span></div>
<p id="identity" class="muted"></p><p id="role-note" class="muted"></p><div id="state-note" class="notice"></div><div id="metrics" class="metrics"></div>
<div class="grid"><section>
<div class="panel"><div class="row"><h2>观测轨迹</h2><span id="frame-label" class="small muted"></span></div>
<img id="frame" class="frame" alt="保存的机器人观测画面" hidden><div id="camera-frames" class="media-grid"></div><div id="no-frame" class="empty">此条件尚无可播放的观测帧</div>
<div class="controls"><button id="previous" aria-label="上一帧">←</button><button id="play">播放</button><button id="next" aria-label="下一帧">→</button><input id="scrub" type="range" min="0" max="0" value="0" aria-label="观测帧"><select id="speed" aria-label="播放速度"><option value="1000">1 帧 / 秒</option><option value="500">2 帧 / 秒</option><option value="250">4 帧 / 秒</option></select></div>
<p class="muted small">按记录的控制步排序，仅播放实际保存的观测帧；帧间间隔不代表真实运行时间，也不代表每个控制步都有图像。</p>
<details><summary>当前观测状态</summary><pre id="observation"></pre></details></div>
<div class="panel"><h2>保存的相机视频</h2><div id="videos" class="media-grid"></div><p class="muted small">原始视频按自身编码帧率播放，与上方采样观测独立；未假定视频帧与动作步一一对应。</p></div>
<div class="panel"><h2>配置与上下文</h2><details open><summary>实际监督参数与预算</summary><pre id="supervision-config"></pre></details><details><summary>实验配置 / 运行元数据</summary><pre id="run-config"></pre></details><details><summary>原始结果</summary><pre id="raw-result"></pre></details><details><summary>整批实验元数据</summary><pre id="batch-config"></pre></details></div>
</section><aside>
<div class="panel"><h2>筛查 · 判定 · 修复</h2><p class="small muted">选择事件查看对应的观测与模型调用。事件顺序保留实际记录顺序。</p><p id="event-summary" class="event-summary"></p><div id="events" class="event-list"></div><details open><summary>所选事件记录</summary><pre id="event-detail"></pre></details></div>
<div class="panel"><h2>模型调用审计</h2><select id="call-select" aria-label="模型调用"></select><p id="call-state" class="muted small"></p><details open><summary>模型响应</summary><pre id="call-output"></pre></details><details><summary>输入提示词</summary><pre id="call-prompt"></pre></details><details><summary>调用元数据 / 用量</summary><pre id="call-meta"></pre></details><details><summary>当前轮的窗口 / 检查点 / 示范图像</summary><div id="call-images" class="call-images"></div></details></div>
</aside></div><div id="warnings" class="notice"></div><footer id="footer"></footer>
</main><script id="dashboard-data" type="application/json">__DASHBOARD_DATA__</script>
<script>
'use strict';
const data=JSON.parse(document.getElementById('dashboard-data').textContent);
const $=id=>document.getElementById(id), pretty=x=>JSON.stringify(x,null,2);
const text=(id,value)=>{$(id).textContent=value==null?'未记录':String(value)};
let selected=0, frameIndex=0, eventIndex=-1, timer=null;
const labels={pending:'等待执行',waiting_for_service:'等待 Qwen 服务',infrastructure_error:'运行环境错误',protocol_invalid:'协议不符（不计分）',interrupted:'已中断',running:'运行中',completed:'执行完成',success:'执行完成',failed:'执行失败',blocked:'未能启动',unavailable:'不可用',skipped:'未执行',unknown:'状态未记录'};
const eventsLabel={policy_window:'策略窗口',screen:'筛查',judgment:'专家判定',verification:'修复复核',repair:'执行修复',repair_budget_exhausted:'修复预算耗尽',error:'运行错误',additional_review:'补充判定'};
const condition=()=>data.conditions[selected];
function stop(){if(timer!==null)clearInterval(timer);timer=null;text('play','播放')}
function resultLabel(c){return c.success===true?'任务成功':c.success===false?'任务未成功':'未获得有效终局评分'}
function renderCards(){const target=$('conditions');target.replaceChildren();data.conditions.forEach((c,i)=>{const b=document.createElement('button');b.className='condition'+(i===selected?' active':'');b.setAttribute('aria-pressed',String(i===selected));const strong=document.createElement('strong');strong.textContent=c.label||c.name;const state=document.createElement('span');state.className='tag';state.textContent=labels[c.status]||c.status;const small=document.createElement('small');small.textContent=resultLabel(c);b.append(strong,state,small);b.onclick=()=>choose(i);target.append(b)})}
function metric(label,value){const box=document.createElement('div');box.className='metric';const name=document.createElement('span');name.textContent=label;const val=document.createElement('b');val.textContent=value==null?'—':String(value);box.append(name,val);$('metrics').append(box)}
function choose(i){stop();selected=i;frameIndex=0;eventIndex=-1;const c=condition();renderCards();text('condition-title',c.label||c.name);text('condition-status',(labels[c.status]||c.status)+' · '+resultLabel(c));text('identity','任务 '+(c.task??c.run.task??'未记录')+'  /  seed '+(c.seed??'未记录')+(c.format==='spotter_shell'?'  /  episode '+(c.episode??c.result.driver_result?.episode??'未记录'):'  /  layout '+(c.layout??'未记录')));text('state-note',c.reason||'');const meta=c.metadata||{};text('role-note',meta.judge?('判定：'+meta.judge+'  /  筛查：'+(meta.screener||'关闭')+(meta.paper_reproduction===false?'  ·  本实验含模型或通道替换，不标记为原论文复现。':'')):'');$('metrics').replaceChildren();metric(c.format==='spotter_shell'?'最后记录步':'执行步数',c.result.steps);metric('策略窗口',c.result.windows);metric('已记录完整调用',c.result.review_calls);metric('干预次数',c.result.interventions);metric('保存观测帧',c.frames.length);text('supervision-config',pretty(c.result.supervision||c.config?.supervision||{}));text('run-config',pretty({condition:Object.fromEntries(Object.entries(c).filter(([k])=>!['frames','events','calls','videos','result','run','warnings','window_details'].includes(k))),run:c.run}));text('raw-result',pretty(c.result));text('batch-config',pretty(data.metadata));text('warnings',c.warnings.join('\n'));$('scrub').max=Math.max(0,c.frames.length-1);for(const id of ['scrub','previous','next','play','speed'])$(id).disabled=!c.frames.length;renderFrame();renderEvents();renderCalls();renderVideos();text('event-detail','请选择一个实际记录事件');text('footer','页面生成时间 '+data.generated_at+' · 页面为生成时的记录快照；新记录写入后需重新生成。')}
function renderFrame(){const c=condition(),f=c.frames[frameIndex];$('scrub').value=frameIndex;const hasImage=Boolean(f?.image);$('frame').hidden=!hasImage;$('no-frame').hidden=hasImage;if(hasImage){$('frame').src=f.image;$('frame').alt='步骤 '+f.step+' 的机器人观测';}else{$('frame').removeAttribute('src');text('no-frame',f?'此观测的图像文件不可用':'此条件尚无可播放的观测帧')}text('frame-label',f?'观测 '+(frameIndex+1)+' / '+c.frames.length+' · 控制步 '+f.step:'无观测');text('observation',f?pretty({...f,window_evidence:c.window_details?.[f.window]}):'未记录');const gallery=$('camera-frames');gallery.replaceChildren();if(f?.cameras&&Object.keys(f.cameras).length){$('frame').hidden=true;for(const [name,url] of Object.entries(f.cameras)){const box=document.createElement('div'),img=document.createElement('img'),caption=document.createElement('p');img.src=url;img.alt=name+' step '+f.step;img.style.width='100%';caption.textContent=name;caption.className='small muted';box.append(img,caption);gallery.append(box)}}}
function shift(delta){const c=condition();frameIndex=Math.min(Math.max(0,frameIndex+delta),Math.max(0,c.frames.length-1));renderFrame()}
function renderEvents(){const c=condition(),target=$('events');target.replaceChildren();const counts={};c.events.forEach((e,i)=>{counts[e.event]=(counts[e.event]||0)+1;const b=document.createElement('button');b.className='event'+(i===eventIndex?' active':'');const title=document.createElement('span');title.textContent=(eventsLabel[e.event]||e.event)+' · '+(e.display_step==null?'未记录步骤':'step '+e.display_step)+(e.risk==null?'':' · risk '+e.risk);const note=document.createElement('small');note.textContent=e.reason||e.decision||(e.actions!=null?e.actions+' 个策略动作':'');b.append(title,note);b.onclick=()=>selectEvent(i);target.append(b)});if(!c.events.length){const note=document.createElement('p');note.className='muted';note.textContent='尚无监督事件';target.append(note)}text('event-summary',Object.entries(counts).map(([k,v])=>(eventsLabel[k]||k)+' '+v).join(' · '));}
function selectEvent(i){eventIndex=i;const c=condition(),event=c.events[i];text('event-detail',pretty(event));if(event.display_step!=null&&c.frames.length){let best=0;c.frames.forEach((f,j)=>{if(Math.abs(f.step-event.display_step)<Math.abs(c.frames[best].step-event.display_step))best=j});frameIndex=best;renderFrame()}if(event.call_index!=null){$('call-select').value=event.call_index;renderCall(event.call_index)}renderEvents()}
function renderCalls(){const target=$('call-select');target.replaceChildren();condition().calls.forEach((call,i)=>{const option=document.createElement('option');option.value=i;option.textContent=call.directory+' · '+(call.metadata.model||'模型未记录')+(call.complete?'':' · 未完成');target.append(option)});target.disabled=!condition().calls.length;renderCall(0)}
function renderCall(i){const call=condition().calls[i];text('call-state',call?(call.complete?'已保存调用元数据与响应':'调用未完成或缺少记录'):'尚无模型调用记录');text('call-output',call?.output==null?'尚无有效响应':pretty(call.output));text('call-prompt',call?.prompt??'尚无输入记录');text('call-meta',call?pretty(call.metadata):'未记录');const target=$('call-images');target.replaceChildren();for(const source of call?.images||[]){const node=document.createElement(source.url?'img':'p');if(source.url){node.src=source.url;node.alt=source.name;node.loading='lazy'}else{node.textContent=source.name+' · 图像不在本批次目录中'}target.append(node)}}
function renderVideos(){const target=$('videos');target.replaceChildren();for(const item of condition().videos){const box=document.createElement('div'),v=document.createElement('video'),caption=document.createElement('p');v.src=item.url;v.controls=true;v.preload='metadata';caption.className='small muted';caption.textContent=item.name;box.append(v,caption);target.append(box)}if(!condition().videos.length){const p=document.createElement('p');p.className='muted';p.textContent='未记录视频文件；上方支持播放实际保存的相机帧';target.append(p)}}
$('previous').onclick=()=>{stop();shift(-1)};$('next').onclick=()=>{stop();shift(1)};$('scrub').oninput=()=>{stop();frameIndex=Number($('scrub').value);renderFrame()};$('call-select').onchange=()=>renderCall(Number($('call-select').value));$('speed').onchange=()=>{if(timer!==null){stop();$('play').click()}};$('play').onclick=()=>{if(timer!==null){stop();return}if(!condition().frames.length)return;if(frameIndex>=condition().frames.length-1)frameIndex=0;renderFrame();text('play','暂停');timer=setInterval(()=>{if(frameIndex>=condition().frames.length-1){stop();return}shift(1)},Number($('speed').value))};$('frame').onerror=()=>{$('frame').hidden=true;$('no-frame').hidden=false;text('no-frame','图像文件无法加载，请确认页面与运行目录位于原位置')};document.title=data.title;text('title',data.title);const notes=data.metadata.notes||data.metadata.protocol_note||data.metadata.description;if(notes){$('batch-note').hidden=false;text('batch-note',Array.isArray(notes)?notes.join('\n'):notes)}const initial=data.conditions.findIndex(c=>c.frames.length>0);choose(initial<0?0:initial);
</script></body></html>'''
