"""Inspect native outputs without treating process completion as task success."""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

from robot.policy import RoboICLPolicy


def doctor(policy: RoboICLPolicy) -> dict:
    checks = []

    def check(name, operation):
        try:
            detail = operation()
            checks.append({"name": name, "ok": True, "detail": detail})
        except (ValueError, OSError, KeyError, subprocess.SubprocessError) as exc:
            checks.append({"name": name, "ok": False, "detail": str(exc)})

    def exists(path, executable=False):
        if not path.is_file() or (executable and not os.access(path, os.X_OK)):
            raise FileNotFoundError(str(path))
        return str(path)

    check("RoboICL source", policy.validate_source)
    check("method configuration", policy.describe)
    c = policy.config
    for name in ("policy_python", "sim_python"):
        check(name, lambda name=name: exists(getattr(c, name), executable=True))
    actual_task = c.task + ("_random" if c.variant == "random" else "")
    layout = (
        c.data_root
        / "Assets/Eval_Layout/RoboDojo/arx_x5"
        / str(c.seed)
        / f"{actual_task}_{c.layout}.json"
    )
    check("selected layout", lambda: exists(layout))
    check("asset provenance manifest", lambda: exists(c.data_root / ".roboicl-assets.json"))
    if c.shots:

        def reference_check():
            reference = Path(policy.describe()["reference"])
            return [
                exists(reference / name)
                for name in ("train_reference_bundle.json", "verification.json")
            ]

        check("one-shot reference", reference_check)

    def upstream_check():
        lock = json.loads((c.source_root / "configs/upstream.lock.json").read_text())
        for entry in lock["packages"]:
            path = c.source_root / entry["path"]
            if not (path / ".git").exists():
                raise FileNotFoundError(
                    f"Uninitialized submodule: {path}; run git submodule update --init --recursive"
                )
            head = subprocess.check_output(
                ["git", "-C", str(path), "rev-parse", "HEAD"], text=True, stderr=subprocess.PIPE
            ).strip()
            if head != entry["commit"]:
                raise ValueError(f"{entry['name']}: expected {entry['commit']}, got {head}")
            dirty = subprocess.check_output(
                ["git", "-C", str(path), "status", "--porcelain"], text=True
            ).strip()
            if dirty:
                raise ValueError(f"{entry['name']}: upstream checkout is dirty")
        return "all four pinned upstream checkouts present and clean"

    check("RoboICL upstream dependencies", upstream_check)
    return {
        "ok": all(row["ok"] for row in checks),
        "checks": checks,
        "scope": "Paths and revisions only. Use check for upstream preflight; capture for actual camera initialization.",
    }


def collect_result(native_root: Path, config, returncode: int, mode: str) -> dict:
    result = {
        "method": "roboicl",
        "mode": mode,
        "returncode": returncode,
        "completed": False,
        "scored": False,
        "success": None,
    }
    if mode == "check":
        result.update(
            completed=returncode == 0,
            status="preflight_passed" if returncode == 0 else "preflight_failed",
        )
        return result
    episodes = sorted(native_root.glob("*/run.json"))
    if len(episodes) != 1:
        result.update(
            status="incomplete", error=f"Expected one upstream episode, found {len(episodes)}"
        )
        return result
    episode = episodes[0].parent
    result["episode"] = str(episode)
    record = json.loads(episodes[0].read_text())
    arguments = record.get("arguments", {})
    expected = {
        "task": config.task,
        "shots": config.shots,
        "seed": config.seed,
        "layout": config.layout,
        "variant": config.variant,
    }
    if any(arguments.get(key) != value for key, value in expected.items()):
        result.update(
            status="invalid_result",
            error="Upstream episode identity differs from selected configuration",
        )
        return result
    status_path = episode / "status.json"
    if not status_path.is_file():
        result.update(status="incomplete", error="Missing upstream status.json")
        return result
    status = json.loads(status_path.read_text())
    result["upstream_status"] = status
    if mode == "capture":
        complete = (
            returncode == 0
            and status.get("returncode") == 0
            and status.get("status") == "capture_complete_no_api"
        )
        result.update(
            status="capture_complete" if complete else "capture_failed", completed=complete
        )
        return result
    native_file = episode / "result.json"
    if not native_file.is_file():
        result.update(status="incomplete", error="Missing native result.json")
        return result
    native = json.loads(native_file.read_text())
    details = list(native.get("details", {}).values())
    valid = (
        native.get("eval_time") == 1
        and len(details) == 1
        and details[0].get("layout_id") == config.layout
        and type(details[0].get("success")) is bool
    )
    result.update(native_result=str(native_file), native=native)
    if not valid:
        result.update(
            status="invalid_result", error="Native result does not match one scored selected layout"
        )
        return result
    result.update(scored=True, success=details[0]["success"], score=native.get("score"))
    complete = (
        returncode == 0
        and status.get("returncode") == 0
        and status.get("status") == "scored"
        and not native.get("policy_error")
    )
    result.update(completed=complete, status="scored" if complete else "scored_with_error")
    return result
