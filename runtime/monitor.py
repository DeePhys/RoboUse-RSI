"""Launch the pinned episode runner and forward interruption to its cleanup."""

from __future__ import annotations

import os
import signal
import subprocess
from pathlib import Path

from benchmark.env_wrapper import collect_result
from runtime.state import prepare_run, write_json


def run(policy, output: Path, mode: str = "run") -> dict:
    output = output.absolute()
    description = policy.describe()
    if mode == "run" and (
        not os.environ.get("ASTRA_API_KEY") or not description["profile"].get("endpoint")
    ):
        raise ValueError(
            "Run requires external ASTRA_API_KEY and endpoint (config.endpoint or ASTRA_ENDPOINT)"
        )
    profile = prepare_run(output, description)
    command = policy.command(profile, output / "native", mode)
    write_json(
        output / "invocation.json",
        {"command": command, "cwd": str(policy.config.source_root), "mode": mode},
    )
    env = os.environ.copy()
    env.pop("PYTHONHOME", None)
    # Keep repository-local OpenRSI packages out of upstream's import path.
    env["PYTHONPATH"] = str(policy.config.source_root)
    env["PYTHONNOUSERSITE"] = "1"
    previous = signal.getsignal(signal.SIGTERM)
    previous_interrupt = signal.getsignal(signal.SIGINT)

    def interrupt(*_):
        raise KeyboardInterrupt

    signal.signal(signal.SIGTERM, interrupt)
    process = None
    interrupted = False
    try:
        with (output / "runner.log").open("w", encoding="utf-8") as log:
            process = subprocess.Popen(
                command,
                cwd=policy.config.source_root,
                env=env,
                stdout=log,
                stderr=subprocess.STDOUT,
                start_new_session=True,
            )
            try:
                returncode = process.wait()
            except KeyboardInterrupt:
                interrupted = True
                # Upstream owns separately grouped simulator/policy children.
                # Give its finally block time to stop both; do not kill only
                # the parent and strand those children.
                signal.signal(signal.SIGINT, signal.SIG_IGN)
                signal.signal(signal.SIGTERM, signal.SIG_IGN)
                if process.poll() is None:
                    try:
                        process.send_signal(signal.SIGTERM)
                    except ProcessLookupError:
                        pass
                process.wait()
                returncode = 130
        try:
            result = collect_result(output / "native", policy.config, returncode, mode)
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
            result = {
                "completed": False,
                "scored": False,
                "success": None,
                "returncode": returncode,
                "status": "invalid_result",
                "error": str(exc),
            }
        if interrupted:
            result.update(completed=False, returncode=130, status="interrupted")
        write_json(output / "result.json", result)
        return result
    except OSError as exc:
        result = {
            "completed": False,
            "scored": False,
            "success": None,
            "returncode": 1,
            "status": "launch_failed",
            "error": str(exc),
        }
        write_json(output / "result.json", result)
        return result
    finally:
        signal.signal(signal.SIGTERM, previous)
        if interrupted:
            signal.signal(signal.SIGINT, previous_interrupt)
