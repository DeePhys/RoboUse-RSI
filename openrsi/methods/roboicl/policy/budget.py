# Adapted from RoboICL (MIT), commit 17b379a6deea33f71bd31e05bd60d1daf627acfb.
# See licenses/RoboICL-MIT.txt; runtime implementation is owned by OpenRSI.
from __future__ import annotations

import json
import os
import time
from pathlib import Path

from openrsi.methods.roboicl.policy.observations import ObservationState


class InferenceBudget(ObservationState):
    def _restore_offline_reference_checks(self):
        """Restore a persisted audit after the RPC server resets the model.

        The WebSocket harness calls ``reset()`` at the beginning of every
        episode.  ``LegacyModel.reset`` intentionally clears episode state,
        including ``train_reference_checks``; for a portable TRAIN bundle the
        original HDF5 may be absent, so the checked verification sidecar must
        be restored after that reset instead of triggering a source reread.
        """
        from openrsi.integrations.benchmarks.references.robodojo.reference_bundle import (
            is_reference_bundle,
        )

        if not getattr(self, "demo", None) or not is_reference_bundle(self.demo):
            return
        data_root = Path(os.environ.get("OPENRSI_DATA_ROOT", ".")).expanduser()
        sources = []
        for item in self.demo.get("episodes", []):
            source = Path(item.get("source_file", "")).expanduser()
            sources.append(source if source.is_absolute() else data_root / source)
        if not sources or not any(not source.is_file() for source in sources):
            return
        demo_path = os.environ.get("ASTRA_DEMO_MANIFEST")
        if not demo_path:
            return
        verification_path = Path(demo_path).with_name("verification.json")
        if not verification_path.is_file():
            return
        candidate = json.loads(verification_path.read_text(encoding="utf-8"))
        if candidate.get("passed") is True and candidate.get("source_sha256") == self.demo.get(
            "sha256"
        ):
            self.train_reference_checks = candidate

    def reset(self):
        super().reset()
        self._restore_offline_reference_checks()

    def __init__(self, cfg):
        super().__init__(cfg)
        self.max_chunk = 8
        self.max_output = 1536
        self.effort = os.environ.get("ASTRA_REASONING_EFFORT", "medium")
        self.request_count = 0
        self.reported_tokens = 0
        self.reserved_tokens = 0
        self.pending_reserved_tokens = 0
        self.started = time.monotonic()
        self.budget_poisoned = False
        self.max_requests = 4
        self.max_total_tokens = 60000
        self.max_seconds = 600
        self.demo = None
        demo_path = os.environ.get("ASTRA_DEMO_MANIFEST")
        if demo_path:
            self.demo = json.loads(Path(demo_path).read_text(encoding="utf-8"))
            from openrsi.config.icl_tasks import supported_task

            if not supported_task(self.demo.get("task")):
                raise ValueError("This smoke demonstration requires a supported task")
            from openrsi.integrations.benchmarks.references.robodojo.reference_bundle import (
                is_reference_bundle,
                validate_bundle,
            )

            if is_reference_bundle(self.demo):
                if (
                    not hasattr(self, "dialogue_config")
                    or self.dialogue_config.demo_message_format != "tool_calls"
                ):
                    raise ValueError(
                        "TRAIN bundles require the dialogue harness with tool-call demonstrations"
                    )
                validate_bundle(self.demo)
                # Prefer a persisted source audit only for portable bundles
                # whose original HDF5 is unavailable.  When every source is
                # local, dialogue_policy re-reads and verifies the HDF5.
                self._restore_offline_reference_checks()
            elif len(self.demo["examples"]) != 5:
                raise ValueError("Exactly five demo examples required")
            if self.demo.get("variant") == "train_action_chunks_world_ee_delta_v1" and not hasattr(
                self, "dialogue_config"
            ):
                raise ValueError(
                    "Action tensor demonstrations require the dialogue harness; bounded mode would omit actions"
                )

    def _time_limit_reached(self):
        return self.max_seconds is not None and time.monotonic() - self.started >= self.max_seconds

    def _request(self, payload):
        if self.cfg.get("planner") is not None:
            from openrsi.methods.roboicl.policy.planner import bound_request

            return bound_request(self, payload, self.cfg["planner"])
        if self.cfg.get("provider", "responses") == "codex":
            from openrsi.methods.roboicl.policy.planner import codex_request

            return codex_request(self, payload)
        from openrsi.methods.roboicl.policy.requests import request

        return request(self, payload)

    def close(self):
        if hasattr(self, "_service_runtime"):
            self._service_runtime.close()
