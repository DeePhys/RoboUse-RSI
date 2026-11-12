# Adapted from RoboProbe (Apache-2.0); see licenses/RoboProbe-Apache-2.0.txt.
"""RoboProbe planner transport, retries and isolated HTTP requests."""

from __future__ import annotations

import json
import os
import random
import re
import signal
import subprocess
import sys
import time
import uuid
from collections.abc import Callable, Mapping, Sequence
from typing import Any

from openrsi.config.motion_planning import (
    _DEFAULT_API_STYLE,
    _DEFAULT_HARD_TIMEOUT_S,
    _DEFAULT_KEY_ENV,
    _DEFAULT_MAX_RETRIES,
    _DEFAULT_REASONING_EFFORT,
    _DEFAULT_TIMEOUT_S,
    _RETRY_BACKOFF,
    _optional_bool,
    _optional_int,
    api_key_pool,
    client_config_from_env,
)
from openrsi.core.motion import CapabilityFailure, InfrastructureFailure
from openrsi.core.recording import record_evidence
from openrsi.integrations.providers.tool_responses import (
    ReasoningReplayStore,
    chat_messages_to_responses_input,
    chat_tools_to_responses_tools,
    responses_to_chat_completion,
    session_headers,
)


def responses_base_url(endpoint: str) -> str:
    """Derive the Responses base URL from the chat/completions endpoint.

    AIDP serves chat/completions under ``.../online/v2/crawl`` while the
    Responses API lives directly under ``.../online``.
    """
    trimmed = endpoint.rstrip("/")
    for suffix in ("/v2/crawl", "/v1/crawl", "/crawl"):
        if trimmed.endswith(suffix):
            return trimmed[: -len(suffix)]
    return trimmed


def _retry_delay_seconds(
    attempt: int,
    error: InfrastructureFailure,
    *,
    jitter: Callable[[], float] = random.random,
) -> float:
    """How long to wait before the next attempt, spread across callers.

    A sweep starts every rollout at once, so their first planner calls -- and,
    on a fixed backoff, every retry after them -- arrive in the same second and
    draw the same rate limit again. The delay is jittered across one backoff
    step so a burst that was rejected together comes back spread out.
    """
    if error.retry_after_s is not None and error.retry_after_s > 0:
        return float(error.retry_after_s)
    step = _RETRY_BACKOFF[min(attempt, len(_RETRY_BACKOFF) - 1)]
    return step * (1.0 + jitter())


def _infrastructure_failure(
    message: str,
    *,
    status: int | None = None,
    retry_after_s: float | None = None,
) -> InfrastructureFailure:
    retryable = False
    if status in {408, 429} or (status is not None and status >= 500):
        retryable = True
    return InfrastructureFailure(
        message, retryable=retryable, retry_after_s=retry_after_s, status=status
    )


def _model_refusal_from_error(error: Exception) -> CapabilityFailure | None:
    body = getattr(error, "body", None)
    if isinstance(body, dict):
        code = str(body.get("error", {}).get("code", "")).lower()
        if any(token in code for token in ("content_filter", "content_policy", "refusal")):
            return CapabilityFailure(f"model refusal: {code}")
    message = str(error).lower()
    if any(token in message for token in ("content filter", "content_policy", "refusal")):
        return CapabilityFailure(f"model refusal: {error}")
    return None


# AIDP wraps its business error codes in HTTP 400, so the status alone reads as
# a malformed request that will never succeed. -4003 is "downstream parameter
# error", which the vendor documents as recoverable by retry -- it is what a
# PTU/PayGo switch behind the gateway looks like. Named here because a fatal
# verdict throws the whole rollout attempt away, cold start included.
_RETRYABLE_GATEWAY_CODES = frozenset({"-4003"})


def _gateway_code_is_retryable(error: Exception) -> bool:
    body = getattr(error, "body", None)
    if not isinstance(body, dict):
        return False
    detail = body.get("error", body)
    if not isinstance(detail, dict):
        return False
    return str(detail.get("code", "")).strip() in _RETRYABLE_GATEWAY_CODES


_SAFE_PROVIDER_FIELD = re.compile(r"[A-Za-z0-9_.\[\]/:-]{1,120}")


def _provider_error_suffix(error: Exception) -> str:
    body = getattr(error, "body", None)
    if not isinstance(body, dict):
        return ""
    detail = body.get("error", body)
    if not isinstance(detail, dict):
        return ""
    fields: list[str] = []
    for name in ("type", "code", "param"):
        value = detail.get(name)
        if value is None:
            continue
        text = str(value)
        if _SAFE_PROVIDER_FIELD.fullmatch(text):
            fields.append(f"{name}={text}")
    return f" ({', '.join(fields)})" if fields else ""


def classify_openai_error(error: Exception) -> CapabilityFailure | InfrastructureFailure:
    status = getattr(error, "status_code", None)
    if status is not None:
        detail = _provider_error_suffix(error)
        if (refusal := _model_refusal_from_error(error)) is not None:
            return refusal
        if status in {408, 429} or status >= 500:
            wrapped = _infrastructure_failure(f"HTTP {status}{detail}", status=status)
        elif status in {401, 403}:
            # The credential, not the request: a key with no grant for this
            # deployment, a revoked key, or an account out of quota. The
            # provider's own message is still dropped -- it sometimes quotes the
            # key back -- so the run carries only the status and the verdict.
            return InfrastructureFailure(
                f"HTTP {status} client error{detail}",
                retryable=False,
                status=status,
                key_unusable=True,
            )
        elif 400 <= status < 500:
            return InfrastructureFailure(
                f"HTTP {status} client error{detail}",
                retryable=_gateway_code_is_retryable(error),
                status=status,
            )
        else:
            return InfrastructureFailure(f"HTTP {status} provider error{detail}", retryable=False)
        response = getattr(error, "response", None)
        headers = getattr(response, "headers", None)
        if headers is not None:
            retry_after = headers.get("retry-after") or headers.get("Retry-After")
            if retry_after is not None:
                try:
                    wrapped.retry_after_s = float(retry_after)
                except (TypeError, ValueError):
                    pass
        return wrapped
    error_name = type(error).__name__.lower()
    if "timeout" in error_name or "connection" in error_name:
        return InfrastructureFailure(str(error), retryable=True)
    if (refusal := _model_refusal_from_error(error)) is not None:
        return refusal
    return InfrastructureFailure(str(error), retryable=False)


def _validate_completion_shape(response: dict[str, Any]) -> None:
    choices = response.get("choices")
    if not isinstance(choices, list) or not choices:
        raise InfrastructureFailure("provider returned no choices")
    message = choices[0].get("message")
    if not isinstance(message, dict):
        raise InfrastructureFailure("provider returned a malformed message")
    finish_reason = str(choices[0].get("finish_reason") or "")
    if finish_reason in {"content_filter", "content_policy"}:
        raise CapabilityFailure(f"model refusal: finish_reason={finish_reason}")


class AzureAgentClient:
    """Azure client with bounded retry on transient failures.

    Talks to the Responses API by default and returns chat-shaped results, so
    the agent keeps its chat ``messages`` plumbing. ``L3_INSPECT_API_STYLE=chat``
    restores chat/completions, which cannot carry reasoning alongside tools.
    """

    def __init__(
        self,
        *,
        model: str,
        azure_endpoint: str,
        api_version: str,
        api_key: str | None = None,
        api_keys: Sequence[tuple[str, str]] | None = None,
        timeout_s: float = _DEFAULT_TIMEOUT_S,
        hard_timeout_s: float = _DEFAULT_HARD_TIMEOUT_S,
        max_retries: int = _DEFAULT_MAX_RETRIES,
        complete_fn: Callable[..., dict[str, Any]] | None = None,
        session_id: str | None = None,
        api_style: str = _DEFAULT_API_STYLE,
        reasoning_effort: str = _DEFAULT_REASONING_EFFORT,
        provider: str = "azure",
    ) -> None:
        self.model = model
        self.azure_endpoint = azure_endpoint
        self.api_version = api_version
        self.provider = provider
        self._keys = list(api_keys or [])
        if api_key and not self._keys:
            self._keys = [(_DEFAULT_KEY_ENV.split(",")[0], api_key)]
        if not self._keys:
            raise InfrastructureFailure("no API key was given to the client")
        self._active = 0
        # Which slot each key occupies, fixed at construction. Retiring a key
        # shortens self._keys, so its position there renumbers the survivors and
        # would reattribute every status recorded before the retirement.
        self._key_slot = {name: index for index, (name, _) in enumerate(self._keys)}
        self._status_tally: dict[str, dict[str, int]] = {}
        self.timeout_s = timeout_s
        self.hard_timeout_s = hard_timeout_s
        self.max_retries = max_retries
        self._complete_fn = complete_fn
        self.session_id = session_id
        self.api_style = api_style
        self.reasoning_effort = reasoning_effort
        # Reasoning items carry resource-bound encrypted state, so they live
        # here rather than in the agent's chat message list.
        self.reasoning_store = ReasoningReplayStore()

    def reset_session(self, session_id: str | None) -> None:
        self.session_id = session_id
        self.reasoning_store.clear()

    @property
    def api_key(self) -> str:
        """The key the next request will be signed with."""
        return self._keys[self._active][1]

    @property
    def api_key_env(self) -> str:
        """The variable the active key came from. Safe to log; the key is not."""
        return self._keys[self._active][0]

    @property
    def api_key_envs(self) -> list[str]:
        return [name for name, _ in self._keys]

    def provider_status(self) -> dict[str, dict[str, int]]:
        """What the provider answered, per key, as a count per status code.

        The only durable record of a provider-side failure. The messages are
        dropped on purpose -- they sometimes quote the key back -- and the
        status otherwise reaches nothing but the stderr of a log that may not
        outlive the machine, so a sweep that lost its slots to 429s leaves no
        evidence of it.

        Keyed by slot rather than by variable name because the transcript
        redacts both any field whose name contains ``api_key`` and the key
        variables' own names, either of which would blank this out. Slot N is
        the Nth name in ``L3_INSPECT_API_KEY_ENV``.
        """
        return {slot: dict(counts) for slot, counts in self._status_tally.items()}

    def _record_status(self, error: InfrastructureFailure) -> None:
        """Attributed to the key in use now, before any rotation moves off it."""
        slot = f"key{self._key_slot.get(self.api_key_env, '?')}"
        # Timeouts and connection resets carry no status and are the other way a
        # slot is lost, so they are counted rather than dropped.
        code = "no_status" if error.status is None else str(error.status)
        counts = self._status_tally.setdefault(slot, {})
        counts[code] = counts.get(code, 0) + 1

    def _moved_off_the_active_key(self, error: InfrastructureFailure, throttled: set[str]) -> bool:
        """Spend a different key when this one, not the provider, is the problem.

        Returns True when the call is worth repeating right away rather than
        after a backoff, which is the whole reason to carry a second key: a rate
        limit belongs to the account, so another account can serve the request
        now. ``throttled`` remembers, within one call, which keys have already
        answered with one, so two exhausted keys fall through to the ordinary
        backoff instead of ping-ponging between themselves.
        """
        if error.key_unusable:
            return self._retire_active_key()
        if error.status != 429:
            return False
        throttled.add(self.api_key_env)
        spare = next(
            (index for index, (name, _) in enumerate(self._keys) if name not in throttled),
            None,
        )
        if spare is None:
            return False
        was = self.api_key_env
        self._active = spare
        self._left_the_account_behind()
        print(
            f"[L3 inspect] {was} is rate limited; continuing on {self.api_key_env}",
            flush=True,
        )
        return True

    def _left_the_account_behind(self) -> None:
        """Drop the state the key that just went away owned.

        Reasoning items are encrypted against the resource that produced them
        and the sticky session names a resource on that same account, so under
        the next key the provider rejects both as bad input items -- an HTTP
        400 whose -4003 points at ``input[N]`` -- instead of answering. The
        dialogue itself is untouched; only the reasoning chain restarts.
        """
        self.reasoning_store.clear()
        if self.session_id:
            self.session_id = uuid.uuid4().hex

    def _retire_active_key(self) -> bool:
        """Drop a key the provider will not serve this model with at all.

        Not transient and not the model's fault: the key belongs to an account
        that was never granted this deployment, or has lost the grant. Keeping
        it in the pool costs a wasted call every time rotation reaches it, and
        failing the run on it would make one account's missing permission look
        like the model refusing the task.
        """
        retired = self.api_key_env
        self._keys = [(name, key) for name, key in self._keys if name != retired]
        if not self._keys:
            return False
        self._active = 0
        self._left_the_account_behind()
        print(
            f"[L3 inspect] {retired} cannot serve {self.model}; continuing on {self.api_key_env}",
            flush=True,
        )
        return True

    @classmethod
    def from_env(
        cls,
        env: Mapping[str, str],
        *,
        complete_fn: Callable[..., dict[str, Any]] | None = None,
        session_id: str | None = None,
    ) -> AzureAgentClient:
        config = client_config_from_env(env)
        key_env = str(config["api_key_env"])
        api_keys = api_key_pool(env, key_env)
        if not api_keys:
            raise InfrastructureFailure(
                f"API key environment variable {key_env!r} is unset or empty"
            )
        max_retries = _optional_int(env, "L3_INSPECT_MAX_RETRIES", _DEFAULT_MAX_RETRIES)
        keep_all_images = _optional_bool(env, "L3_INSPECT_KEEP_ALL_IMAGES", True)
        api_style = str(config["api_style"])
        pin_session = bool(config["pin_session"])
        if not pin_session:
            # Moonshot caches prefixes itself; AIDP sticky-session headers
            # would be unrecognized extra fields on that host.
            session_id = None
        elif session_id is None and (keep_all_images or api_style == "responses"):
            session_id = uuid.uuid4().hex
        elif not keep_all_images and api_style != "responses":
            # Stubbing older images rewrites history, which breaks a stateful
            # session; on the Responses path the session is required regardless,
            # since it also pins the Azure resource that owns reasoning items.
            session_id = None
        return cls(
            model=str(config["model"]),
            azure_endpoint=str(config["azure_endpoint"]),
            api_version=str(config["api_version"]),
            api_keys=api_keys,
            timeout_s=float(config["timeout_s"]),
            hard_timeout_s=float(config["hard_timeout_s"]),
            max_retries=max_retries,
            complete_fn=complete_fn,
            session_id=session_id,
            api_style=api_style,
            reasoning_effort=str(config["reasoning_effort"]),
            provider=str(config["provider"]),
        )

    def complete(
        self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]
    ) -> dict[str, Any]:
        attempts = 0
        # Per call, so a key throttled on one turn is reached for again on the
        # next: a rate limit lasts seconds, and an episode lasts minutes.
        throttled: set[str] = set()
        while True:
            try:
                if self._complete_fn is not None:
                    response = self._complete_fn(messages, tools)
                elif self.hard_timeout_s > 0:
                    response = self._isolated_azure_complete(messages, tools)
                else:
                    response = self._azure_complete(messages, tools)
                _validate_completion_shape(response)
                return response
            except CapabilityFailure:
                raise
            except InfrastructureFailure as error:
                failure = error
            except Exception as error:
                classified = classify_openai_error(error)
                if isinstance(classified, CapabilityFailure):
                    raise classified from error
                failure = classified
            self._record_status(failure)
            # Raised out here rather than in the handler: another key is worth
            # trying before the retry budget is, and a failure re-raised outside
            # the block carries no provider exception as its context, which is
            # what keeps a quoted-back key out of the traceback.
            if self._moved_off_the_active_key(failure, throttled):
                continue
            if not failure.retryable or attempts >= self.max_retries:
                raise failure
            time.sleep(_retry_delay_seconds(attempts, failure))
            attempts += 1

    def _isolated_azure_complete(
        self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]
    ) -> dict[str, Any]:
        request = (
            self._responses_request(messages, tools)
            if self.uses_responses_api()
            else self._chat_request(messages, tools)
        )
        payload = {
            "api_style": self.api_style,
            "provider": self.provider,
            "model": self.model,
            "azure_endpoint": self.azure_endpoint,
            "api_version": self.api_version,
            "key_env": self.api_key_env,
            "timeout_s": self.timeout_s,
            "request": request,
        }
        worker_env = os.environ.copy()
        worker_env[self.api_key_env] = self.api_key
        record_evidence("llm", "request.submitted", body=request)
        process = subprocess.Popen(
            [sys.executable, "-m", "openrsi.cli.tool_worker"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            start_new_session=True,
            env=worker_env,
        )
        try:
            stdout, _stderr = process.communicate(json.dumps(payload), timeout=self.hard_timeout_s)
        except subprocess.TimeoutExpired:
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            process.communicate()
            raise InfrastructureFailure(
                f"planner HTTP hard deadline exceeded after {self.hard_timeout_s:g}s",
                retryable=True,
            ) from None
        if process.returncode != 0:
            raise InfrastructureFailure(
                f"planner HTTP worker exited with status {process.returncode}",
                retryable=True,
            )
        try:
            envelope = json.loads(stdout)
            failure = envelope.get("failure")
            if failure is not None:
                if failure.get("kind") == "capability":
                    raise CapabilityFailure(str(failure["message"]))
                if failure.get("kind") != "infrastructure":
                    raise KeyError("unknown worker failure kind")
                raise InfrastructureFailure(
                    str(failure["message"]),
                    retryable=bool(failure.get("retryable")),
                    retry_after_s=failure.get("retry_after_s"),
                    status=failure.get("status"),
                    key_unusable=bool(failure.get("key_unusable")),
                )
            response = dict(envelope["response"])
        except (CapabilityFailure, InfrastructureFailure):
            raise
        except (KeyError, TypeError, ValueError, json.JSONDecodeError):
            raise InfrastructureFailure(
                "planner HTTP worker returned an unreadable response",
                retryable=True,
            ) from None
        record_evidence("llm", "response.received", body=response)
        if self.uses_responses_api():
            return responses_to_chat_completion(response, reasoning_store=self.reasoning_store)
        return response

    def uses_responses_api(self) -> bool:
        return self.api_style == "responses"

    def _chat_request(
        self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]
    ) -> dict[str, Any]:
        request: dict[str, Any] = {
            "model": self.model.split("/", 1)[-1],
            "messages": messages,
            "tools": tools or None,
            "parallel_tool_calls": False,
            "reasoning_effort": self.reasoning_effort,
        }
        if self.session_id:
            request["extra_headers"] = session_headers(self.session_id)
        return request

    def _responses_request(
        self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]
    ) -> dict[str, Any]:
        request: dict[str, Any] = {
            "model": self.model.split("/", 1)[-1],
            "input": chat_messages_to_responses_input(
                messages, reasoning_store=self.reasoning_store
            ),
        }
        if tools:
            request["tools"] = chat_tools_to_responses_tools(tools)
            request["parallel_tool_calls"] = False
        if self.reasoning_effort:
            request["reasoning"] = {"effort": self.reasoning_effort}
        if self.session_id:
            request["extra_headers"] = session_headers(self.session_id)
        return request

    def _azure_complete(
        self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]
    ) -> dict[str, Any]:
        if self.uses_responses_api():
            return self._responses_complete(messages, tools)
        try:
            if self.provider == "openai":
                from openai import OpenAI

                client = OpenAI(
                    api_key=self.api_key,
                    base_url=self.azure_endpoint,
                    max_retries=0,
                    timeout=self.timeout_s,
                )
            else:
                from openai import AzureOpenAI

                client = AzureOpenAI(
                    azure_endpoint=self.azure_endpoint,
                    api_key=self.api_key,
                    api_version=self.api_version,
                    max_retries=0,
                    timeout=self.timeout_s,
                )
        except ImportError:
            raise InfrastructureFailure("openai package is not installed") from None
        except Exception:
            raise InfrastructureFailure("failed to construct Azure client") from None
        request = self._chat_request(messages, tools)
        try:
            record_evidence("llm", "request.submitted", body=request)
            response = client.chat.completions.create(**request)
        except Exception as error:
            raise classify_openai_error(error) from None
        try:
            body = json.loads(response.model_dump_json())
            record_evidence("llm", "response.received", body=body)
            return body
        except (TypeError, ValueError, json.JSONDecodeError):
            raise InfrastructureFailure("provider returned malformed JSON") from None

    def _responses_complete(
        self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]
    ) -> dict[str, Any]:
        try:
            from openai import OpenAI
        except ImportError:
            raise InfrastructureFailure("openai package is not installed") from None
        try:
            client = OpenAI(
                api_key=self.api_key,
                base_url=responses_base_url(self.azure_endpoint),
                max_retries=0,
                timeout=self.timeout_s,
            )
        except Exception:
            raise InfrastructureFailure("failed to construct Azure client") from None
        request = self._responses_request(messages, tools)
        try:
            record_evidence("llm", "request.submitted", body=request)
            response = client.responses.create(**request)
            record_evidence("llm", "response.received", body=json.loads(response.model_dump_json()))
        except Exception as error:
            raise classify_openai_error(error) from None
        try:
            return responses_to_chat_completion(response, reasoning_store=self.reasoning_store)
        except (TypeError, ValueError) as error:
            raise InfrastructureFailure(
                f"provider returned an unreadable response: {error}"
            ) from None
