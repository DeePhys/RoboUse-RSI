"""Select a RoboProbe workflow at the existing native evaluation boundary."""

import types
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
        "L3_INSPECT_TRACE_DIR",
        "L3_INSPECT_CODEX_DIR",
        "L3_INSPECT_ICL_ROOT",
        "L3_INSPECT_ICL_TEXT_ROOT",
        "L3_INSPECT_PRIOR_TRANSCRIPT",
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
    environment.setdefault("L3_INSPECT_TRACE_DIR", str(Path(results_root) / "roboprobe"))
    resolve_environment_paths(environment)


def bind_rollout(environment, name):
    if name == "roboprobe_joint":
        from openrsi.runtime.roboprobe.joint import eval_one_episode
    elif name == "roboprobe_eef":
        from openrsi.runtime.roboprobe.eef import eval_one_episode
    else:
        raise ValueError(f"Unknown RoboProbe rollout: {name}")

    def rollout(instance):
        return eval_one_episode(instance, instance.model_client)

    environment.eval_one_episode = types.MethodType(rollout, environment)
