# Adapted from RoboICL (MIT), commit 17b379a6deea33f71bd31e05bd60d1daf627acfb.
# See licenses/RoboICL-MIT.txt; runtime implementation is owned by OpenRSI.
"""Observation-only RoboDojo policy; derived from the imported Responses harness.

No checkpoint, expert trajectory, task implementation or simulator object lookup
is used. Each episode owns its visual archive, executed-action ledger and memory.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from uuid import uuid4

from openrsi.components.detection.action_tracking import tracking_receipt
from openrsi.integrations.benchmarks.observations.robodojo_schema import CAMERAS, STATE_KEYS
from openrsi.integrations.providers.responses_protocol import (
    validate_api_mode,
    validate_endpoint,
)
from openrsi.utils.image.encoding import image_url
from openrsi.utils.serialization import plain


class ObservationState:
    def __init__(self, model_cfg):
        self.cfg = model_cfg
        self.api_mode = validate_api_mode(
            os.environ.get("ASTRA_API_MODE") or model_cfg.get("api_mode", "responses")
        )
        self.endpoint = validate_endpoint(
            self.api_mode,
            os.environ.get("ASTRA_ENDPOINT")
            or model_cfg.get("endpoint")
            or "https://api.openai.com/v1/responses",
        )
        self.model_name = model_cfg.get("model", "gpt-6-astra")
        self.api_key = os.environ.get("ASTRA_API_KEY")
        if not self.api_key and model_cfg.get("provider", "responses") == "responses":
            raise RuntimeError("ASTRA_API_KEY is required (use the private credential launcher)")
        self.effort = os.environ.get(
            "ASTRA_REASONING_EFFORT", model_cfg.get("reasoning_effort", "xhigh")
        )
        self.max_chunk = int(model_cfg.get("max_chunk", 32))
        configured_output = model_cfg.get("max_output_tokens")
        self.max_output = int(configured_output) if configured_output is not None else None
        self.max_rounds = int(model_cfg.get("max_tool_rounds", 16))
        self.retrievable_history = os.environ.get("ASTRA_RETRIEVABLE_HISTORY", "0") == "1"
        self.log_root = Path(os.environ.get("ASTRA_LOG_DIR", "eval_result/astra_traces"))
        self.reset()

    def reset(self):
        self.archive = {}
        self.head_calibration_context = None
        self.train_reference_checks = None
        self.ledger = []
        self.decisions = []
        self.memory = ""
        self.step = None
        self.episode_id = uuid4().hex
        self.episode_dir = self.log_root / self.episode_id

    def _log(self, name, value):
        self.episode_dir.mkdir(parents=True, exist_ok=True)
        with (self.episode_dir / name).open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(plain(value), ensure_ascii=False, allow_nan=False) + "\n")

    def update_obs(self, obs):
        meta = obs.get("astra_meta", {})
        step = int(meta.get("step", len(self.archive)))
        if step in self.archive:
            self.step = step
            return
        if meta.get("head_calibration_context") is not None:
            if self.head_calibration_context is not None or self.archive:
                raise ValueError("Head calibration can only initialize an empty episode")
            self.head_calibration_context = plain(meta["head_calibration_context"])
            self._log("head_calibration_context.jsonl", self.head_calibration_context)
            # DialogueModel may have loaded a persisted verification sidecar
            # for a portable bundle whose original HDF5 is not present.  Do
            # not discard that checked report and attempt an unavailable
            # source re-read on the first live observation.
            if getattr(self, "demo", None) and self.train_reference_checks is None:
                from openrsi.integrations.benchmarks.references.robodojo.reference_checks import (
                    verify_training_manifest,
                )

                self.train_reference_checks = verify_training_manifest(self.demo)
                self._log("train_reference_checks.jsonl", self.train_reference_checks)
        # Whitelist proprioception and RGB only: no object truth or rewards.
        entry = {
            "step": step,
            "state": {
                k: plain(obs.get("state", {})[k]) for k in STATE_KEYS if k in obs.get("state", {})
            },
            "instruction": str(obs.get("instruction", "")),
            "images": {name: image_url(obs["vision"][name]["color"]) for name in CAMERAS},
        }
        if meta.get("max_episode_steps") is not None:
            entry["max_episode_steps"] = int(meta["max_episode_steps"])
        self.archive[step] = entry
        self.step = step
        if meta.get("executed_action") is not None:
            submitted = plain(meta["executed_action"])
            self.ledger.append(
                {
                    "resulting_step": step,
                    "executed_action": submitted,
                    "state_after": entry["state"],
                    "tracking": tracking_receipt(submitted, entry["state"]),
                }
            )
            if meta.get("controller_event"):
                self.ledger[-1]["controller_event"] = plain(meta["controller_event"])
        self._log("observations.jsonl", entry)

    def update_obs_batch(self, obs):
        if len(obs) != 1:
            raise ValueError("Use one Astra policy session per environment")
        self.update_obs(obs[0])

    def get_action_batch(self, env_idx_list=None):
        return [self.get_action()]
