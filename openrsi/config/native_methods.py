"""Pure validation of method-specific settings; never starts services."""

import math
from pathlib import Path

EMERGE_PROMPTS = Path(__file__).parent / "prompts" / "emerge"


def validate_native_methods(config):
    method = config.get("method", {}).get("name", "agent")
    for name in ("emerge", "embodied_evo"):
        if (name in config) != (method == name):
            raise ValueError(f"{name} method and settings must be selected together")
        if name in config and not isinstance(config[name], dict):
            raise ValueError(f"{name} settings must be a mapping")
    if "emerge" in config:
        s = config["emerge"]
        if set(s) - {"verifier_role", "workspace", "max_recoveries"} or not s.get("verifier_role"):
            raise ValueError("EMERGE requires verifier_role")
        v = s.get("max_recoveries", 2)
        if type(v) is not int or v < 0:
            raise ValueError("max_recoveries must be nonnegative")
        if config["agent"].get("kind", "structured") != "structured" or "replay" in config:
            raise ValueError("EMERGE requires structured planning without replay")
        if "workspace" in s and (not isinstance(s["workspace"], str) or not s["workspace"]):
            raise ValueError("EMERGE workspace must be an explicit path")
    if "embodied_evo" in config:
        s = config["embodied_evo"]
        if set(s) - {
            "phase",
            "knowledge_root",
            "frozen_root",
            "timeout",
            "max_executions",
            "max_steps",
        }:
            raise ValueError("Unknown EmbodiedEvo settings")
        if s.get("phase") not in ("playground", "test") or not all(
            isinstance(s.get(k), str) and s[k] for k in ("knowledge_root", "frozen_root")
        ):
            raise ValueError("EmbodiedEvo requires phase and knowledge/frozen paths")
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
        if "replay" in config:
            raise ValueError("EmbodiedEvo code sessions cannot use plan replay")
