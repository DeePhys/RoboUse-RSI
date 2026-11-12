# Adapted from RoboProbe (Apache-2.0); see licenses/RoboProbe-Apache-2.0.txt.
"""RoboProbe configuration parsing; provider construction belongs to integrations."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

import numpy as np

from openrsi.core.motion import InfrastructureFailure


@dataclass(frozen=True)
class Planner:
    """One model, with the call surface it will answer function tools on.

    The three travel together because the surface decides how much of the
    model an arm actually gets: on chat/completions astra accepts no
    reasoning_effort but "none" once tools are registered, so a condition put
    on the wrong surface can still return plausible tool calls while thinking
    not at all.

    A planner may leave ``endpoint`` / ``api_key_env`` unset and inherit the
    public runtime defaults. Provider-specific endpoints and credentials are
    supplied through environment variables.
    """

    model: str
    api_style: str
    api_version: str
    endpoint: str | None = None
    api_key_env: str | None = None
    reasoning_effort: str | None = None
    timeout_s: float | None = None
    provider: str = "azure"
    pin_session: bool = True


#: The planners a run can name, keyed by the short name that identifies the
#: condition everywhere else: the run id, the arm, the console column.
#:
#: astra and gpt55 stay on the Responses API so that an arm differs from
#: another arm by its model and nothing else. gpt-5.5 does answer on
#: chat/completions, and with a reasoning_effort there, unlike astra -- but
#: running those two conditions on different surfaces would make the
#: comparison about the surface as much as the model. kimi is the same
#: Responses shape against Moonshot rather than AIDP.
PLANNERS: dict[str, Planner] = {
    "astra": Planner("gpt-6-astra", "responses", "2024-03-01-preview"),
    "gpt55": Planner("gpt-5.5-2026-04-24", "responses", "2024-03-01-preview"),
    "kimi": Planner(
        "kimi-k3",
        "responses",
        "2024-03-01-preview",
        endpoint="https://api.moonshot.cn/v1",
        api_key_env="MOONSHOT_API_KEY",
        reasoning_effort="high",
        timeout_s=180.0,
        provider="openai",
        pin_session=False,
    ),
}
DEFAULT_PLANNER = "astra"

#: Variables the run reads keys from, in the order it reaches for them.
#:
#: More than one because a rate limit is a property of the account, not of the
#: model: a sweep's ceiling is one key's quota, and a second key raises it
#: without changing what is being measured. Names that are unset contribute
#: nothing, so the same launch works unchanged on a machine that has only the
#: first one.
_DEFAULT_KEY_ENV = "OPENAI_API_KEY,OPENAI_API_KEY_BACKUP"
_DEFAULT_MODEL = PLANNERS[DEFAULT_PLANNER].model
_DEFAULT_API_VERSION = PLANNERS[DEFAULT_PLANNER].api_version
_DEFAULT_API_STYLE = PLANNERS[DEFAULT_PLANNER].api_style
_DEFAULT_REASONING_EFFORT = "medium"
#: Kimi K3 only accepts low / high / max. The L3 default "medium" and the
#: unused "none" are folded onto the nearest legal values so a kimi run does
#: not have to restate effort just to start.
_KIMI_REASONING_EFFORT = {
    "none": "low",
    "low": "low",
    "medium": "high",
    "high": "high",
    "max": "max",
}
_DEFAULT_MAX_LLM_CALLS = 100
_DEFAULT_MAX_RETRIES = 12
_DEFAULT_TIMEOUT_S = 60.0
_DEFAULT_HARD_TIMEOUT_S = 0.0
_DEFAULT_IMAGE_HORIZON = 2
# imitate_sorting_sequence: the opposite arm replays a per-layout trajectory
# while the policy must hold still, and moving one step early ends the episode
# at zero. Across the 65 scripted trajectories that replay takes 396-566 env
# steps, so the wait covers the longest with margin rather than the average.
# Calling the planner during it would burn the LLM budget on hold-still turns
# and still never see the sequence unless those frames are kept.
_IMITATE_SORTING_WATCH_S = 24.0
_IMITATE_SORTING_WATCH_SAMPLE_S = 1.0
_WATCH_MESSAGE_PREFIX = "DEMONSTRATION WATCH FRAME"
_TRUE_VALUES = {"1", "true", "yes", "on"}
_FALSE_VALUES = {"0", "false", "no", "off"}
_MIN_SECRET_LEN = 4
# A sweep runs every rollout against one account, so a rate limit is the
# steady state and not a blip: the ladder has to outlast a throttling window
# rather than probe it twice. It stops doubling at the cap because past that
# point a retry is only waiting, and a shard that waits longer than a few
# minutes is holding its GPU for nothing.
_RETRY_BACKOFF = (1.0, 2.0, 4.0, 8.0, 16.0, 30.0)


def _optional_str(env: Mapping[str, str], key: str, default: str) -> str:
    raw = env.get(key)
    if raw is None or str(raw).strip() == "":
        return default
    return str(raw)


def _optional_int(env: Mapping[str, str], key: str, default: int) -> int:
    raw = env.get(key)
    if raw is None or str(raw).strip() == "":
        return default
    try:
        return int(str(raw).strip())
    except ValueError:
        raise InfrastructureFailure(
            f"{key}={raw!r} is not a whole number; unset it to use {default}."
        ) from None


def _optional_absent_int(env: Mapping[str, str], key: str) -> int | None:
    """Like ``_optional_int`` but ``None`` when the key is unset.

    Unset and ``0`` are different for ``L3_INSPECT_DEFER_LLM_UNTIL_ENV_STEP``:
    unset keeps per-task defaults, ``0`` turns every defer off.
    """
    raw = env.get(key)
    if raw is None or str(raw).strip() == "":
        return None
    try:
        return int(str(raw).strip())
    except ValueError:
        raise InfrastructureFailure(f"{key}={raw!r} is not a whole number.") from None


def _base_task_name(task_name: str | None) -> str:
    if not task_name:
        return ""
    return task_name.strip().removesuffix("_random")


def _defer_llm_plan(
    *,
    task_name: str | None,
    control_hz: float,
    env_until: int | None,
    env_tasks: set[str],
    env_sample_every: int | None,
) -> tuple[int, int]:
    """How long to hold before the first LLM call, and how often to sample.

    ``sample_every`` of 0 means one blind chunk with no watch-frame history.
    """
    base = _base_task_name(task_name)
    builtin_until = 0
    builtin_sample = 0
    if base == "imitate_sorting_sequence" and np.isfinite(control_hz) and control_hz > 0:
        builtin_until = int(round(_IMITATE_SORTING_WATCH_S * control_hz))
        builtin_sample = max(1, int(round(_IMITATE_SORTING_WATCH_SAMPLE_S * control_hz)))

    def _with_sample(until: int, default_sample: int) -> tuple[int, int]:
        if until <= 0:
            return 0, 0
        sample = default_sample
        if env_sample_every is not None:
            sample = max(0, env_sample_every)
        return until, sample

    if env_until is None:
        return _with_sample(builtin_until, builtin_sample)
    if env_until <= 0:
        return 0, 0
    named = _base_task_name(task_name)
    if env_tasks and (named in env_tasks or (task_name or "").strip() in env_tasks):
        return _with_sample(env_until, builtin_sample)
    return _with_sample(builtin_until, builtin_sample)


def _optional_bool(env: Mapping[str, str], key: str, default: bool) -> bool:
    raw = env.get(key)
    if raw is None or str(raw).strip() == "":
        return default
    token = str(raw).strip().lower()
    if token in _TRUE_VALUES:
        return True
    if token in _FALSE_VALUES:
        return False
    raise InfrastructureFailure(
        f"{key}={raw!r} is not a boolean; use 1/0, true/false, or unset it to use {int(default)}."
    ) from None


def _optional_float(env: Mapping[str, str], key: str, default: float) -> float:
    raw = env.get(key)
    if raw is None or str(raw).strip() == "":
        return default
    try:
        return float(str(raw).strip())
    except ValueError:
        raise InfrastructureFailure(
            f"{key}={raw!r} is not a number; unset it to use {default}."
        ) from None


def validate_rgb_only_depth(env: Mapping[str, str]) -> None:
    """Reject depth rendering; misconfiguration is infrastructure, not capability."""
    depth = _optional_str(env, "L3_INSPECT_DEPTH", "off").lower()
    if depth != "off":
        raise InfrastructureFailure(
            "RoboDojo_Agent_L3_Inspect is RGB-only; set L3_INSPECT_DEPTH=off or unset it.",
            retryable=False,
        )


def planner_name(env: Mapping[str, str]) -> str:
    """Which planner this run names, defaulting to the one it always was.

    Unset means ``astra``, so every run recorded before there was a choice is
    still correctly described by its own trace.
    """
    name = _optional_str(env, "L3_INSPECT_PLANNER", DEFAULT_PLANNER).strip()
    if name not in PLANNERS:
        known = ", ".join(sorted(PLANNERS))
        raise InfrastructureFailure(
            f"L3_INSPECT_PLANNER={name!r} is not a planner this adapter knows; "
            f"expected one of: {known}"
        )
    return name


def _required_base_url(env: Mapping[str, str], planner: Planner) -> str:
    """The host is a launch choice, not a planner default.

    A missing URL used to fall through to ``https://api.openai.com/v1`` and
    then time out on the first call. Refuse here so that failure is named.
    """
    raw = env.get("L3_INSPECT_BASE_URL")
    if raw is None or str(raw).strip() == "":
        hint = ""
        if planner.endpoint:
            hint = f" For {planner_name(env)}, that is typically {planner.endpoint}."
        raise InfrastructureFailure(
            "L3_INSPECT_BASE_URL is unset or empty. Export the provider's "
            "OpenAI-compatible /v1 base URL; there is no default host." + hint
        )
    return str(raw).strip()


def _reasoning_effort_for(name: str, requested: str) -> str:
    """Map a requested effort onto the values this planner's provider accepts."""
    if name != "kimi":
        return requested
    mapped = _KIMI_REASONING_EFFORT.get(requested.strip().lower())
    if mapped is None:
        legal = ", ".join(sorted(_KIMI_REASONING_EFFORT))
        raise InfrastructureFailure(
            f"L3_INSPECT_REASONING_EFFORT={requested!r} is not a Kimi K3 "
            f"effort; expected one of: {legal}"
        )
    return mapped


def client_config_from_env(env: Mapping[str, str]) -> dict[str, Any]:
    """Resolve Azure client settings from ``L3_INSPECT_*`` keys.

    The planner supplies the model and the surface it is served on; the three
    ``L3_INSPECT_MODEL`` / ``_API_STYLE`` / ``_API_VERSION`` keys still win
    where they are set, which is how a new model is tried before it earns a
    name in ``PLANNERS``. Key names, timeout and session pinning travel with
    the planner as well: kimi is Moonshot, not AIDP. The host does not: a
    missing ``L3_INSPECT_BASE_URL`` used to fall through to api.openai.com
    and time out, so it is required.
    """
    name = planner_name(env)
    planner = PLANNERS[name]
    transport = _optional_str(env, "L3_INSPECT_TRANSPORT", "http").strip().lower()
    if transport not in {"http", "codex"}:
        raise InfrastructureFailure("L3_INSPECT_TRANSPORT must be http or codex")
    codex = transport == "codex"
    hard_timeout_s = _optional_float(env, "L3_INSPECT_HARD_TIMEOUT_S", _DEFAULT_HARD_TIMEOUT_S)
    if not 0 <= hard_timeout_s < float("inf"):
        raise InfrastructureFailure(
            "L3_INSPECT_HARD_TIMEOUT_S must be finite and nonnegative; use 0 to disable it."
        )
    timeout_default = (
        360.0
        if codex
        else (planner.timeout_s if planner.timeout_s is not None else _DEFAULT_TIMEOUT_S)
    )
    reasoning_default = planner.reasoning_effort or _DEFAULT_REASONING_EFFORT
    return {
        "planner": name,
        "transport": transport,
        "model": _optional_str(env, "L3_INSPECT_MODEL", planner.model),
        "azure_endpoint": None if codex else _required_base_url(env, planner),
        "api_version": _optional_str(env, "L3_INSPECT_API_VERSION", planner.api_version),
        "api_key_env": ""
        if codex
        else _optional_str(env, "L3_INSPECT_API_KEY_ENV", planner.api_key_env or _DEFAULT_KEY_ENV),
        "timeout_s": _optional_float(env, "L3_INSPECT_TIMEOUT_S", timeout_default),
        "hard_timeout_s": hard_timeout_s,
        "api_style": "codex_structured"
        if codex
        else _optional_str(env, "L3_INSPECT_API_STYLE", planner.api_style).lower(),
        "reasoning_effort": _reasoning_effort_for(
            name,
            _optional_str(env, "L3_INSPECT_REASONING_EFFORT", reasoning_default),
        ),
        "provider": "codex" if codex else planner.provider,
        "pin_session": False if codex else planner.pin_session,
    }


def api_key_pool(env: Mapping[str, str], names: str) -> list[tuple[str, str]]:
    """The keys this run may spend, paired with the variable each came from.

    ``names`` is a comma-separated list so that adding a key is adding a value
    to the environment, not a decision made at launch: the run reaches for the
    next one itself when the provider throttles the one it is on.

    Keys are deduplicated by value, since the same key reached through two
    names is one account and rotating between them would only look like relief.
    """
    pool: list[tuple[str, str]] = []
    seen: set[str] = set()
    for name in (part.strip() for part in names.split(",")):
        if not name:
            continue
        key = str(env.get(name, "")).strip()
        if not key or key in seen:
            continue
        seen.add(key)
        pool.append((name, key))
    return pool
