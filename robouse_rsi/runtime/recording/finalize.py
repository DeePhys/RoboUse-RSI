"""Finalize run media and training products after the durable writer closes."""

import json
import warnings
from pathlib import Path

from robouse_rsi.utils.io.json import atomic_json
from robouse_rsi.utils.redaction import redact


def finalize_run(root, *, owned, mode):
    root = Path(root)
    if not (root / "manifest.json").is_file():
        return  # A temporary caller-owned experiment may already be removed.
    manifest = json.loads((root / "manifest.json").read_text())
    result = json.loads((root / "result.json").read_text())
    if owned and result["execution"]["status"] not in {"running", "not_started"}:
        try:
            from robouse_rsi.runtime.recording.media import finalize_media

            finalize_media(root)
        except Exception as exc:
            manifest = json.loads((root / "manifest.json").read_text())
            manifest["recording"]["media_export"] = {"status": "error", "reason": redact(str(exc))}
            atomic_json(root / "manifest.json", manifest)
            warnings.warn(
                f"Robot preview unavailable: {redact(str(exc))}", RuntimeWarning, stacklevel=2
            )
        manifest = json.loads((root / "manifest.json").read_text())
    if (
        owned
        and mode != "debug"
        and manifest["recording"].get("target") in {"training", "both"}
        and manifest["recording"].get("primary") not in {"training-v1", "dual-v1"}
        and result["execution"]["status"] not in {"running", "not_started"}
    ):
        try:
            from robouse_rsi.runtime.datasets.recording import finalize_with_runtime

            finalize_with_runtime(root)
        except Exception as exc:
            # Preserve the durable journal when a dependency or schema is
            # unsupported. Never mislabel it as a finalized training dataset.
            manifest = json.loads((root / "manifest.json").read_text())
            message = redact(str(exc)).strip() or type(exc).__name__
            manifest["recording"]["finalization_error"] = message
            atomic_json(root / "manifest.json", manifest)
            warnings.warn(
                f"Training data not finalized; journal retained: {message.splitlines()[-1]}",
                RuntimeWarning,
                stacklevel=2,
            )
