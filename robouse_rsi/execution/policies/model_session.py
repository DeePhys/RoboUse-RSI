# Adapted from RoboICL (MIT), commit 17b379a6deea33f71bd31e05bd60d1daf627acfb.
# See licenses/RoboICL-MIT.txt; runtime implementation is owned by RoboUse-RSI.
"""Model transport, context limits, retry accounting and provider cache evidence.

ActionDialogue supplies conversation state; no task or memory selection is owned here.
"""

import hashlib
import json
import os
import time
from copy import deepcopy
from pathlib import Path

from robouse_rsi.context.assembly.observation_images import validate_prompt_image
from robouse_rsi.execution.policies.requests import BudgetExceeded
from robouse_rsi.integrations.providers.responses_http import RequestTransportError
from robouse_rsi.integrations.providers.responses_protocol import (
    provider_cache_usage,
    to_wire_payload,
    validate_api_mode,
    validate_endpoint,
    without_reasoning_replay,
)
from robouse_rsi.runtime.recording.policy import PolicyRecording


class ModelSession(PolicyRecording):
    """Send dialogue requests within the configured time and token budgets and record provider usage."""

    def __init__(self, model_cfg, dialogue_config):
        self.dialogue_config = dialogue_config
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
        self.request_count = 0
        self.reported_tokens = 0
        self.reserved_tokens = 0
        self.pending_reserved_tokens = 0
        self.started = time.monotonic()
        self.budget_poisoned = False
        c = dialogue_config
        self.max_chunk = c.predict_horizon
        self.max_output = c.max_output_tokens or c.output_token_reservation
        self.effort = os.environ.get("ASTRA_REASONING_EFFORT", c.reasoning_effort)
        self.max_requests = None if c.max_turns is None else c.max_turns * c.max_transport_attempts
        self.max_total_tokens = c.max_total_tokens
        self.max_seconds = c.max_seconds
        self.request_timeout_s = c.request_timeout_s

    def _time_limit_reached(self):
        return self.max_seconds is not None and time.monotonic() - self.started >= self.max_seconds

    def _send_request(self, payload):
        if self.cfg.get("planner") is not None:
            from robouse_rsi.execution.policies.requests import bound_request

            return bound_request(self, payload, self.cfg["planner"])
        if self.cfg.get("provider", "responses") == "codex":
            from robouse_rsi.execution.policies.requests import codex_request

            return codex_request(self, payload)
        from robouse_rsi.execution.policies.requests import request

        return request(self, payload)

    def payload_metrics(self, payload):
        c = self.dialogue_config
        images = []

        def scrub(value):
            if isinstance(value, dict):
                if value.get("type") == "input_image":
                    if value.get("detail") != c.image_detail:
                        raise ValueError(
                            "Image detail differs from the configured TRAIN/LIVE contract"
                        )
                    validate_prompt_image(
                        value["image_url"],
                        profile=c.image_profile,
                        detail=c.image_detail,
                        image_layout=c.image_layout,
                    )
                    images.append(value)
                    return {"type": "input_image", "detail": value["detail"]}
                return {k: scrub(v) for k, v in value.items()}
            if isinstance(value, list):
                return [scrub(v) for v in value]
            return value

        text_bytes = len(json.dumps(scrub(payload), ensure_ascii=False).encode())
        wire_bytes = len(json.dumps(payload).encode())
        reserve = text_bytes + len(images) * 1024 + self.max_output
        if (
            (c.max_context_text_bytes is not None and text_bytes > c.max_context_text_bytes)
            or (c.max_context_images is not None and len(images) > c.max_context_images)
            or (c.max_context_wire_bytes is not None and wire_bytes > c.max_context_wire_bytes)
            or (
                c.max_context_reserved_tokens is not None
                and reserve > c.max_context_reserved_tokens
            )
        ):
            raise BudgetExceeded(
                "Dialogue context cap reached; no truncation, no paid compaction, no request"
            )
        return {
            "text_bytes": text_bytes,
            "image_count": len(images),
            "wire_bytes": wire_bytes,
            "reserved_tokens": reserve,
            "reservation_note": "Estimate assumes no cache discount; not monetary guarantee",
        }

    def _reasoning_replay_status(self, outgoing):
        """Classify replayed reasoning items by comparing their content and original order."""
        expected = self.returned_reasoning_items
        if not outgoing:
            if self.reasoning_replay_disabled:
                return "disabled_after_provider_rejection"
            if not expected:
                return "no_reasoning_items_provided"
        if outgoing == expected:
            return "exact_replay"
        if self.live_memory:
            # Compaction may drop whole chunks. Retained items must match in order.
            remaining = iter(expected)
            if all(any(candidate == item for candidate in remaining) for item in outgoing):
                return "intentional_chunk_compaction"
        return "replay_mismatch"

    def _request(self, payload):
        outgoing_reasoning = [item for item in payload["input"] if item.get("type") == "reasoning"]
        self._log(
            "reasoning_replay.jsonl",
            {
                "turn": self.turns + 1,
                "expected_items": len(self.returned_reasoning_items),
                "outgoing_items": len(outgoing_reasoning),
                "status": self._reasoning_replay_status(outgoing_reasoning),
                "expected_item_sha256": [
                    hashlib.sha256(json.dumps(item, sort_keys=True).encode()).hexdigest()
                    for item in self.returned_reasoning_items
                ],
                "outgoing_item_sha256": [
                    hashlib.sha256(json.dumps(item, sort_keys=True).encode()).hexdigest()
                    for item in outgoing_reasoning
                ],
                "note": "Opaque items compared without decryption; no reasoning item is not evidence of reasoning replay.",
            },
        )
        active_payload = payload
        bounded_failure_counts = {}
        for attempt in range(1, self.dialogue_config.max_transport_attempts + 1):
            try:
                response = self._send_request(active_payload)
                break
            except RequestTransportError as exc:
                if not exc.retryable or attempt >= self.dialogue_config.max_transport_attempts:
                    raise
                if exc.max_attempts is not None:
                    failure_key = (exc.error_code, exc.recovery)
                    bounded_failure_counts[failure_key] = (
                        bounded_failure_counts.get(failure_key, 0) + 1
                    )
                    if bounded_failure_counts[failure_key] >= exc.max_attempts:
                        raise
                recovery = exc.recovery
                removed_reasoning_items = 0
                if recovery == "drop_reasoning_items":
                    active_payload, removed_reasoning_items = without_reasoning_replay(
                        active_payload
                    )
                    if not removed_reasoning_items:
                        # Never turn a deterministic bad-request response into
                        # an identical paid retry.
                        raise
                    self.reasoning_replay_disabled = True
                delay = (
                    0.0
                    if recovery is not None
                    else exc.retry_after_s
                    if exc.retry_after_s is not None
                    else min(2 ** (attempt - 1), 8)
                )
                if self.max_seconds is not None:
                    run_remaining = self.max_seconds - (time.monotonic() - self.started)
                    if delay >= run_remaining:
                        self._log(
                            "network_recovery.jsonl",
                            {
                                "turn": self.turns + 1,
                                "failed_attempt": attempt,
                                "retry_skipped": "run_deadline",
                                "retry_delay_s": delay,
                                "run_remaining_s": max(run_remaining, 0.0),
                                "error_code": exc.error_code,
                                "robot_action_replayed": False,
                            },
                        )
                        raise BudgetExceeded(
                            "harness_timeout: insufficient time for transport retry"
                        ) from exc
                next_wire_payload = to_wire_payload(active_payload, self.api_mode)
                if os.environ.get("ASTRA_STREAM", "0") == "1":
                    next_wire_payload["stream"] = True
                # No response was accepted and no robot actions were dispatched.
                # Conservatively retain the failed attempt's reservation: some
                # terminal/provider failures may still be billed.
                # Transient transport/provider errors and explicitly rebuilt
                # invalid-encrypted-content payloads follow this bounded path.
                self._log(
                    "network_recovery.jsonl",
                    {
                        "turn": self.turns + 1,
                        "failed_attempt": attempt,
                        "next_attempt": attempt + 1,
                        "retained_failed_reservation_tokens": self.pending_reserved_tokens,
                        "error_code": exc.error_code,
                        "recovery": recovery or "same_payload",
                        "removed_reasoning_items": removed_reasoning_items,
                        "retry_delay_s": delay,
                        "next_payload_sha256": hashlib.sha256(
                            json.dumps(next_wire_payload).encode()
                        ).hexdigest(),
                        "possible_duplicate_inference_cost": recovery is None,
                        "robot_action_replayed": False,
                    },
                )
                if recovery is None:
                    time.sleep(delay)
                self.budget_poisoned = False
        self.last_active_payload = deepcopy(active_payload)
        usage = response.get("usage", {})
        cache_usage = provider_cache_usage(usage)
        total = cache_usage["input_tokens"]
        cached = cache_usage["cached_tokens"]
        written = cache_usage["cache_write_tokens"]
        valid = cache_usage["cache_reporting_valid"]
        if valid:
            self.cache_reported_responses += 1
            self.cache_hit_responses += cached > 0
            self.cache_input_tokens += total
            self.cache_read_tokens += cached
            if type(written) is int and written >= 0:
                self.cache_write_tokens += written
        self._log(
            "cache.jsonl",
            {
                "turn": self.turns + 1,
                "stable_prefix_sha256": self.stable_prefix_hash,
                **cache_usage,
                "server_diagnostics": response.get("prompt_cache_diagnostics"),
                "request_has_cache_hit": cached > 0 if valid else None,
                "cached_input_fraction": cached / total if valid and total else None,
                "cumulative_request_hit_rate": self.cache_hit_responses
                / self.cache_reported_responses
                if self.cache_reported_responses
                else None,
                "cumulative_cached_input_fraction": self.cache_read_tokens / self.cache_input_tokens
                if self.cache_input_tokens
                else None,
                "note": "Provider report only; not direct KV inspection or verified invoice",
            },
        )
        return response

    def close(self):
        if hasattr(self, "_service_runtime"):
            self._service_runtime.close()
