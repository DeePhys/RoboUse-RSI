"""Pure validation of optional verification and code-session capabilities."""

import math
from pathlib import Path

EMERGE_PROMPTS = Path(__file__).parent / "prompts" / "emerge"


def validate_execution_features(config):
    method = config.get("method", {}).get("name", "agent")
    if "emerge" in config and "verification" in config:
        raise ValueError("Choose one verification configuration")
    if method in {"emerge", "verified_agent"} and not ({"emerge", "verification"} & config.keys()):
        raise ValueError("Selected verification preset requires verification settings")
    for name in ("emerge", "verification"):
        if name in config and not isinstance(config[name], dict):
            raise ValueError(f"{name} settings must be a mapping")
    verification = "emerge" if "emerge" in config else "verification"
    if verification in config:
        s = config[verification]
        if set(s) - {"verifier_role", "workspace", "max_recoveries"} or not s.get("verifier_role"):
            raise ValueError("Verification requires verifier_role")
        v = s.get("max_recoveries", 2)
        if type(v) is not int or v < 0:
            raise ValueError("max_recoveries must be nonnegative")
        if config["agent"].get("kind", "structured") != "structured" or "replay" in config:
            raise ValueError("Verification requires structured planning without replay")
        if "workspace" in s and (not isinstance(s["workspace"], str) or not s["workspace"]):
            raise ValueError("Verification workspace must be an explicit path")
    if "code_session" in config:
        s = config["code_session"]
        if not isinstance(s, dict):
            raise ValueError("code_session settings must be a mapping")
        if set(s) - {
            "phase",
            "knowledge_root",
            "frozen_root",
            "timeout",
            "max_executions",
            "max_steps",
            "publication",
            "wall_timeout",
        }:
            raise ValueError("Unknown code_session settings")
        if s.get("publication", "agent") not in ("agent", "external"):
            raise ValueError("publication must be agent or external")
        if s.get("phase") not in ("playground", "test") or not all(
            isinstance(s.get(k), str) and s[k] for k in ("knowledge_root", "frozen_root")
        ):
            raise ValueError("code_session requires phase and knowledge/frozen paths")
        if Path(s["knowledge_root"]).resolve() == Path(s["frozen_root"]).resolve():
            raise ValueError("Working and frozen knowledge must be separate")
        timeout = s.get("timeout", 10)
        if (
            type(timeout) not in (int, float)
            or not math.isfinite(timeout)
            or not 0 < timeout <= 300
        ):
            raise ValueError("Invalid code timeout")
        for k in ("max_executions", "max_steps"):
            if type(s.get(k, 10)) is not int or s.get(k, 10) < 1:
                raise ValueError(f"{k} must be positive")
        wall = s.get("wall_timeout", 600)
        if type(wall) not in (int, float) or not math.isfinite(wall) or not 0 < wall <= 86400:
            raise ValueError("wall_timeout must be in (0, 86400]")
        if "replay" in config:
            raise ValueError("Persistent code sessions cannot use plan replay")
