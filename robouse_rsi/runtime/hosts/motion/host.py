"""Select a RoboProbe workflow at the existing native evaluation boundary."""

from pathlib import Path


def apply_reference_defaults(environment):
    """Preserve the reference fixed-layout launch defaults at native entry points.

    The standalone policy classes retain their upstream Python defaults;
    RoboProbe's launch scripts select a two-observation image history.
    """
    kimi = environment.get("L3_INSPECT_PLANNER", "").strip() == "kimi"
    for key, value in (
        ("L3_INSPECT_KEEP_ALL_IMAGES", "0"),
        ("L3_INSPECT_IMAGE_HORIZON", "2"),
        ("L3_INSPECT_REASONING_EFFORT", "high" if kimi else "medium"),
        ("L3_INSPECT_HARD_TIMEOUT_S", "240" if kimi else "90"),
    ):
        if not environment.get(key, "").strip():
            environment[key] = value
    return environment


def resolve_environment_paths(environment):
    """Resolve inherited experiment paths before a launcher changes directory."""
    for key in (
        "ROBOUSE_RSI_MOTION_OUTPUT",
        "L3_INSPECT_CODEX_DIR",
        "L3_INSPECT_ICL_ROOT",
        "L3_INSPECT_ICL_TEXT_ROOT",
    ):
        value = environment.get(key, "").strip()
        if value:
            environment[key] = str(Path(value).expanduser().resolve())
    binary = environment.get("L3_INSPECT_CODEX_BINARY", "").strip()
    if "/" in binary:
        environment["L3_INSPECT_CODEX_BINARY"] = str(Path(binary).expanduser().resolve())
    return environment


def prepare_environment_paths(benchmark_root, results_root, environment):
    """Read embodiment configuration from the benchmark that owns this episode."""
    apply_reference_defaults(environment)
    environment["ROBODOJO_ROOT"] = str(Path(benchmark_root).resolve())
    resolve_environment_paths(environment)


def bind_rollout(environment, name):
    if name == "motion_joint":
        from robouse_rsi.runtime.hosts.motion.joint import eval_one_episode
    elif name == "motion_eef":
        from robouse_rsi.runtime.hosts.motion.eef import eval_one_episode
    else:
        raise ValueError(f"Unknown RoboProbe rollout: {name}")

    from robouse_rsi.evaluation.runners.robodojo import bind_evaluation

    bind_evaluation(environment, eval_one_episode)
