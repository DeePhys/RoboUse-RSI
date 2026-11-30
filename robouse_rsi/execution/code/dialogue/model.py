# Adapted for RoboUse-RSI: package imports and shared execution/recording boundaries.
# Copyright 2026 PyRUA-Lean Contributors.
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     https://www.apache.org/licenses/LICENSE-2.0

"""Request a model decision with transport retries within the episode deadline."""

import random
import time

RATE_LIMIT_MAX_WAIT_S = 120.0


class DialogueModel:
    def __init__(self, transport, base_url, *, timeout_s, retries):
        if transport is None:
            raise ValueError("A model transport must be injected by runtime")
        self.transport = transport
        self.url = base_url.rstrip("/")
        if not self.url.endswith("/chat/completions"):
            self.url += "/chat/completions"
        self.timeout_s = timeout_s
        self.retries = retries
        self.requests = 0
        self.latencies = []
        self.errors = []
        self.warnings = []

    def generate(self, body, *, message_count, remaining, over, wait, event):
        attempt = 0
        limited = 0
        while True:
            attempt += 1
            left = remaining()
            if left <= 0 or over():
                return None
            t0 = time.perf_counter()
            try:
                code, payload = self.transport(self.url, body, min(self.timeout_s, left))
            except Exception as exc:  # noqa: BLE001 - transport errors are retried
                code, payload = 0, f"{type(exc).__name__}: {exc}"
            latency = time.perf_counter() - t0
            self.requests += 1
            ok = code == 200 and isinstance(payload, dict) and payload.get("choices")
            event(
                "request",
                attempt=attempt,
                status_code=code,
                latency_s=round(latency, 3),
                messages=message_count,
                ok=bool(ok),
                error=None if ok else str(payload)[:2000],
            )
            if ok:
                self.latencies.append(round(latency, 3))
                return payload
            message = (
                f"request {self.requests} attempt {attempt}: HTTP {code}: {str(payload)[:500]}"
            )
            if code == 429 and "insufficient_quota" not in str(payload):
                # rate limited: wait it out (only the episode's time limit ends this)
                if limited < 5:
                    self.warnings.append(message)
                limited += 1
                attempt -= 1
                pause = min(RATE_LIMIT_MAX_WAIT_S, 5.0 * 2.0 ** min(limited - 1, 5))
                wait(max(0.0, min(pause * (0.5 + random.random()), remaining())))
                continue
            # 4xx other than 408/429 is our fault (bad request, context overflow): no retry.
            retryable = code in (0, 408, 409, 425) or code >= 500
            if not retryable or attempt > self.retries:
                # Fatal: the episode ends on a provider failure (``errors`` is
                # what play.py judges as planner_error).
                self.errors.append(message)
                return None
            # Recovered by a retry: recorded, but not held against the episode.
            self.warnings.append(message)
            wait(max(0.0, min(60.0, 2.0 * attempt, remaining())))
