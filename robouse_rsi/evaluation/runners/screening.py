#!/usr/bin/env python3
"""Screen a policy window before requesting expert review.

The CLI writes a verdict with a boolean flag. A service failure or malformed
reply flags the window for review and returns exit code 0. A missing screener
module signals a configuration error and returns exit code 3.

The Qwen client holds a shared GPU lease only during the screening request.
"""

from __future__ import annotations

import json
import os
import socket
import sys
import tempfile
import time
from contextlib import nullcontext
from dataclasses import replace
from pathlib import Path

from robouse_rsi.utils.paths import PACKAGE_ROOT

# The built-in screener is a detection component. SCREENER_DIR can point elsewhere,
# for older deployments that keep it outside the repository.
SCREENER_DIR = os.environ.get("SCREENER_DIR") or str(
    PACKAGE_ROOT / "evaluation/detection"
)
# Lease directory (VLLM_LEASE_DIR). An external GPU holder, if one is used, can watch this directory to yield the card;
# if it runs on another machine this must be a path on a shared volume. Unset = no lease coordination (the holder never yields).
_LEASE_DIR = os.environ.get("VLLM_LEASE_DIR", "")
LEASE_DIR = Path(_LEASE_DIR) if _LEASE_DIR else None


def _emit(result: dict, out: str | None) -> None:
    line = json.dumps(result, ensure_ascii=False)
    if out:
        try:
            Path(out).write_text(line + "\n", encoding="utf-8")
        except Exception:
            pass
    print(line)


class _Lease:
    """Lease held while the screener is being called; an external GPU holder, if one is used, can watch for it and yield the card.

    Failing to take the lease does not block the call -- at worst the holder does not yield and the screener is a bit
    slower. Never skip the screener because the lease could not be written (that would be a second failure path besides fail-closed).
    """

    def __init__(self, tag: str) -> None:
        self.path: Path | None = (
            LEASE_DIR / f"{socket.gethostname()}-{os.getpid()}-{tag}"
            if LEASE_DIR
            else None
        )

    def __enter__(self) -> _Lease:
        if LEASE_DIR is None:
            return self
        try:
            LEASE_DIR.mkdir(parents=True, exist_ok=True)
            assert self.path is not None
            self.path.write_text(str(time.time()))
        except Exception:
            self.path = None
        return self

    def __exit__(self, *exc: object) -> None:
        try:
            if self.path is not None:
                self.path.unlink(missing_ok=True)
        except Exception:
            pass


def run_from_options(options) -> int:
    """Screen a window, emit its verdict, and return the CLI exit code."""
    engine = getattr(options, "engine", None) or os.environ.get(
        "SCREENER_ENGINE", "qwen"
    )
    model = getattr(options, "model", None) or os.environ.get("SCREENER_MODEL")
    effort = getattr(options, "effort", None) or os.environ.get(
        "SCREENER_EFFORT", "medium"
    )
    result = {
        "flag": True,
        "risk": None,
        "rule_hit": None,
        "why": "",
        "port": None,
        "dt": None,
        "source": "screener",
        "engine": engine,
    }

    # A missing module prevents the screening arm from running.
    try:
        if Path(SCREENER_DIR).resolve() == PACKAGE_ROOT / "evaluation/detection":
            from robouse_rsi.evaluation.detection import screener
        else:
            sys.path.insert(0, SCREENER_DIR)
            import screener  # type: ignore
    except Exception as exc:
        result["why"] = (
            f"screener not importable from {SCREENER_DIR}: {type(exc).__name__}: {exc}"
        )
        result["source"] = "screener_missing"
        _emit(result, options.out)
        sys.stderr.write(
            "\n" + "=" * 72 + "\n"
            "Failed to import the screener module; cannot run --arm b.\n"
            f"  Looked in: {SCREENER_DIR}\n"
            f"  Error:     {type(exc).__name__}: {exc}\n"
            "Continuing would flag every window -- that is --arm a, not --arm b.\n"
            "Point SCREENER_DIR at the directory containing screener.py, or use --arm a to run the no-screener arm explicitly.\n"
            + "=" * 72
            + "\n"
        )
        return 3

    try:
        from robouse_rsi.config.evaluation.detection import ScreeningSettings
        from robouse_rsi.runtime.services.chat_client import ReplicatedChatClient

        settings = ScreeningSettings.from_environment(os.environ, host=options.host)
        model = model or ("gpt-6-astra" if engine == "codex" else settings.model)
        result["model"] = model
        image = Path(options.montage).read_bytes()
        telemetry = Path(options.telemetry).read_text(
            encoding="utf-8", errors="replace"
        )
        previous_flags = [
            flag.strip().lower() == "true"
            for flag in options.prev_flags.split(",")
            if flag.strip()
        ]
        if engine == "codex":
            from robouse_rsi.runtime.services.screen_client import CodexScreenClient

            directory = (
                Path(options.out)
                .with_suffix("")
                .with_name(Path(options.out).stem + "_codex")
                if options.out
                else Path(tempfile.mkdtemp(prefix="robouse-rsi-screen-codex-"))
            )
            service = CodexScreenClient(
                directory=directory,
                model=model,
                effort=effort,
                timeout=float(os.environ.get("SCREENER_TIMEOUT", settings.timeout)),
            )
            result.update(effort=effort, call_directories=service.calls)
            lease = nullcontext()
        elif engine == "qwen":
            settings = replace(settings, model=model)
            service = ReplicatedChatClient(settings)
            lease = _Lease(options.tag)
        else:
            raise ValueError(f"Unsupported screener engine: {engine}")
        with lease:
            # Native detection owns telemetry interpretation; runtime owns I/O and the GPU lease.
            if Path(SCREENER_DIR).resolve() == PACKAGE_ROOT / "evaluation/detection":
                verdict = screener.screen(
                    image,
                    telemetry,
                    options.task,
                    previous_flags,
                    family=str(options.family),
                    service=service,
                    settings=settings,
                )
            else:
                if engine != "qwen":
                    raise ValueError(
                        "External SCREENER_DIR supports only its Qwen transport"
                    )
                screener.HOST = options.host
                verdict = screener.screen(
                    image, telemetry, options.task, previous_flags
                )
        if not isinstance(verdict, dict) or type(verdict.get("flag")) is not bool:
            result["why"] = (
                f"screener returned {type(verdict).__name__}, treating as flag"
            )
            result["source"] = "fail_closed"
        else:
            result.update(verdict)
            result["flag"] = bool(verdict.get("flag"))
    except Exception as exc:  # fail-closed
        result["why"] = f"{type(exc).__name__}: {exc}"
        result["source"] = "fail_closed"
        result["flag"] = True

    _emit(result, options.out)
    return 0
