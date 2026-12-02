"""Translate validated pipeline configuration to ICL launch arguments."""


def config_arguments(config):
    """Reject settings the official backend cannot honor instead of silently ignoring them."""
    allowed = {
        "benchmark": {"name", "episode", "variant"},
        "agent": {"policy_family", "backend", "model", "endpoint", "provider"},
        "context": {"strategy", "shots"},
        "memory": {"strategy", "capacity"},
        "monitor": {"mode", "strategies"},
        "intervention": {"enabled", "strategies"},
        "run": {
            "gpu",
            "sim_python",
            "policy_python",
            "data_root",
            "results_root",
            "reference",
            "action_horizon",
            "reasoning_effort",
            "harness_profile",
        },
    }
    for section, keys in allowed.items():
        unknown = set(getattr(config, section)) - keys
        if unknown:
            raise ValueError(f"ICL cannot honor {section} settings: {sorted(unknown)}")
    if config.benchmark.get("name") != "robodojo" or config.agent.get("backend") != "api":
        raise ValueError("ICL requires benchmark=robodojo and backend=api")
    if config.context.get("strategy") != "icl" or config.memory.get("strategy") not in {
        "full",
        "anchored",
    }:
        raise ValueError("The policy backend requires icl context with full or anchored memory")
    shots = config.context.get("shots")
    if type(shots) is not int or shots not in (0, 1):
        raise ValueError("context.shots must explicitly be 0 or 1")
    if config.memory.get("strategy") == "anchored":
        capacity = config.memory.get("capacity", 25)
        if type(capacity) is not int or capacity < 1:
            raise ValueError("anchored memory requires a positive integer capacity")
    if (
        config.monitor.get("mode", "off") != "off"
        or config.monitor.get("strategies")
        or config.intervention.get("enabled")
        or config.intervention.get("strategies")
    ):
        raise ValueError(
            "ICL runner disables RoboUse-RSI monitors/interventions; official controller guards remain enabled"
        )
    parts = str(config.benchmark.get("episode", "")).split(":")
    if len(parts) != 3 or not all(x.isdigit() for x in parts[1:]):
        raise ValueError("benchmark.episode must be TASK:SEED:LAYOUT")
    args = [parts[0], "--shots", str(shots), "--seed", parts[1], "--layout", parts[2]]
    if config.memory.get("strategy") == "full" and "capacity" in config.memory:
        raise ValueError("full memory does not accept a sampling capacity")
    args += ["--memory-strategy", config.memory["strategy"]]
    if config.memory["strategy"] == "anchored":
        args += ["--memory-capacity", str(config.memory.get("capacity", 25))]
    if "variant" in config.benchmark:
        args += ["--variant", str(config.benchmark["variant"])]
    for key in ("model", "endpoint", "provider"):
        if config.agent.get(key):
            args += ["--" + key, str(config.agent[key])]
    for key, value in config.run.items():
        args += ["--" + key.replace("_", "-"), str(value)]
    return args
