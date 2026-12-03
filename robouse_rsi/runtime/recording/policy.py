# Adapted from RoboICL (MIT), commit 17b379a6deea33f71bd31e05bd60d1daf627acfb.
# See licenses/RoboICL-MIT.txt; runtime implementation is owned by RoboUse-RSI.
import atexit
import json
import os
from pathlib import Path

from robouse_rsi.config.paths import icl_preset_path


class PolicyRecording:
    """Lazy recorder for a policy with cfg, log_root and request_count attributes."""

    def _recording(self):
        if getattr(self, "_experiment_recorder", None) is None:
            from robouse_rsi.runtime.recording import ExperimentRecorder

            root = Path(os.environ.get("ROBOUSE_RSI_RECORDING_ROOT", self.log_root))
            saved_config = {k: v for k, v in self.cfg.items() if k != "planner"}
            harness = os.environ.get("ASTRA_HARNESS_CONFIG")
            if harness:
                harness_path = icl_preset_path(harness)
                if harness_path.is_file():
                    saved_config["harness"] = json.loads(harness_path.read_text())
            self._experiment_recorder = ExperimentRecorder(
                root,
                saved_config,
                attach=(root / "manifest.json").exists(),
                mode=os.environ.get("ROBOUSE_RSI_RECORDING_MODE", "standard"),
            )
            self.recorder = self._experiment_recorder.episode(
                os.environ.get("ROBOUSE_RSI_EPISODE_ID", "episode_000")
            )

            atexit.register(self._experiment_recorder.close)
        return self.recorder

    def _log(self, name, value):
        recorder = self._recording()
        if (
            name in {"cache_breakpoints.jsonl", "http_transport.jsonl"}
            and recorder.experiment.mode != "debug"
        ):
            return
        if name == "observations.jsonl":
            category, event = "benchmark", "observation.received"
        elif name in {"requests.jsonl", "exchanges.jsonl", "codex_transport.jsonl", "cache.jsonl"}:
            category, event = "llm", name.removesuffix(".jsonl")
        else:
            category, event = "runtime", name.removesuffix(".jsonl")
        recorder.event(
            category,
            event,
            role="planner" if category == "llm" else None,
            operation_id=f"request_{getattr(self, 'request_count', 0):06d}",
            data={"source": name, "record": value},
        )
