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
        if set(s) - {"verifier_role", "workspace", "max_recoveries", "orchestration", "evaluator"}:
            raise ValueError("Unknown verification settings")
        if "evaluator" in s:
            from robouse_rsi.config.extensions import validate_extension

            validate_extension(s["evaluator"])
            if "verifier_role" in s:
                raise ValueError("Choose evaluator or verifier_role")
        elif not s.get("verifier_role"):
            raise ValueError("Verification requires verifier_role or evaluator")
        v = s.get("max_recoveries", 2)
        if type(v) is not int or v < 0:
            raise ValueError("max_recoveries must be nonnegative")
        if config["agent"].get("kind", "structured") != "structured" or "replay" in config:
            raise ValueError("Verification requires structured planning without replay")
        if "workspace" in s and (not isinstance(s["workspace"], str) or not s["workspace"]):
            raise ValueError("Verification workspace must be an explicit path")
        if "orchestration" in s:
            options = s["orchestration"]
            if verification != "emerge" or not isinstance(options, dict):
                raise ValueError("Orchestration requires an emerge configuration mapping")
            if set(options) - {
                "compact_after",
                "history_tail",
                "monitor_every_steps",
                "monitor_tolerance_rad",
                "perception_role",
                "geometry_tool",
            }:
                raise ValueError("Unknown EMERGE orchestration settings")
            if config.get("memory", {}).get("strategy", "full") != "full":
                raise ValueError("EMERGE context consolidation requires full memory input")
            if config.get("planning", {}).get("imagination"):
                raise ValueError("EMERGE orchestration does not yet bind Cosmos imagination")
            if options.get("perception_role") and "perception" not in config:
                raise ValueError("Perception delegation requires a segmentation service")
            if options.get("geometry_tool"):
                if not options.get("perception_role") or not any(
                    t["name"] == options["geometry_tool"] and t["effect"] == "read"
                    for t in config.get("service_tools", [])
                ):
                    raise ValueError("Perception requires a configured read-only geometry tool")
            tolerance = options.get("monitor_tolerance_rad", 0.01)
            if (
                type(tolerance) not in (int, float)
                or not math.isfinite(tolerance)
                or tolerance <= 0
            ):
                raise ValueError("monitor_tolerance_rad must be finite and positive")
            for key, default in (
                ("compact_after", 12),
                ("history_tail", 2),
                ("monitor_every_steps", 1),
            ):
                if type(options.get(key, default)) is not int or options.get(key, default) < 1:
                    raise ValueError(f"{key} must be positive")
            if options.get("history_tail", 2) >= options.get("compact_after", 12):
                raise ValueError("history_tail must be smaller than compact_after")
            if (
                config.get("primitives")
                or config.get("code_session")
                or any(
                    t.get("effect") in ("motion", "policy") for t in config.get("service_tools", [])
                )
            ):
                raise ValueError(
                    "EMERGE monitored execution requires robot.execute_chunk or policy.run"
                )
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
            "context_file",
            "context_sha256",
        }:
            raise ValueError("Unknown code_session settings")
        if s.get("publication", "agent") not in ("agent", "external"):
            raise ValueError("publication must be agent or external")
        if s.get("phase") not in ("playground", "test"):
            raise ValueError("code_session requires phase and knowledge/frozen paths")
        from robouse_rsi.config.knowledge import knowledge_settings

        knowledge_settings(config)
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
        if "context_file" in s or "context_sha256" in s:
            digest = s.get("context_sha256", "")
            if (
                s.get("phase") != "test"
                or not isinstance(s.get("context_file"), str)
                or not s["context_file"]
                or not isinstance(digest, str)
                or len(digest) != 64
                or any(c not in "0123456789abcdef" for c in digest)
            ):
                raise ValueError("Public history context needs a Test-only file and SHA256")
