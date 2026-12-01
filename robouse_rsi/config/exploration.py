"""Configuration validation for experience-generating attempts."""

from copy import deepcopy

from robouse_rsi.config.agent import validate_config
from robouse_rsi.context.protocols.layered_files import safe_name


def validate_exploration(config):
    if set(config) - {
        "run",
        "method",
        "cell",
        "reset",
        "distiller",
        "reference",
        "recording",
        "experiment",
    }:
        raise ValueError("Unknown exploration fields")
    from robouse_rsi.config.recording import validate_recording

    validate_recording(config.get("recording", {}))
    from robouse_rsi.config.experiment import validate_experiment

    validate_experiment(config.get("experiment", {}))
    safe_name(config["cell"])
    run = deepcopy(config["run"])
    settings = run.get("experience", {})
    if settings.get("mode", "evaluate") != "explore":
        raise ValueError("Exploration requires a local writable inbox")
    settings["cell"] = config["cell"]
    run["experience"] = settings
    if "snapshot" in settings:
        raise ValueError(
            "Exploration mutates its local corpus; use a separate frozen copy for evaluation"
        )
    definitions, bindings = validate_config(run)
    env_role = run.get("environment_role", "environment")
    if "result" not in bindings[env_role].operations:
        raise ValueError("Exploration needs the environment's authoritative result operation")
    distiller = config.get("distiller", {})
    if set(distiller) - {"role", "instructions", "factory", "settings"}:
        raise ValueError("Unknown distiller settings")
    role = distiller.get("role", run["agent"].get("role"))
    reflect = config.get("method", {}).get("settings", {}).get("reflect", True)
    if "factory" in distiller:
        from robouse_rsi.config.extensions import validate_extension

        validate_extension(distiller)
    elif reflect and (role not in bindings or "generate" not in bindings[role].operations):
        raise ValueError("Distiller needs a bound generation service")
    if not isinstance(config.get("reset", {}), dict):
        raise ValueError("reset must be an object")
    return run, definitions, bindings
