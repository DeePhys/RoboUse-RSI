"""Explicit deployment catalog; factories are registered code, never user import paths."""

from dataclasses import dataclass


@dataclass(frozen=True)
class ModelDefinition:
    factory: str
    benchmarks: tuple[str, ...]
    observation_format: str
    action_format: str
    kind: str = "model"


POLICIES = {
    "pi05_libero_rlinf": ModelDefinition(
        "robouse_rsi.integrations.models.pi05_libero:Model",
        ("libero_pro",),
        "libero.rgb_state",
        "libero.osc_vector",
    ),
    "pi05_rlinf": ModelDefinition(
        "robouse_rsi.integrations.models.pi05_rlinf:Model",
        ("robodojo",),
        "robodojo.rgb_state",
        "robodojo.joint_vector",
    ),
    "pi05_flash": ModelDefinition(
        "robouse_rsi.integrations.models.pi05_flash:Model",
        ("robodojo",),
        "robodojo.rgb_state",
        "robodojo.joint_vector",
    ),
    "icl": ModelDefinition(
        "robouse_rsi.methods.robo_icl.policy:ICLAgent",
        ("robodojo",),
        "robodojo.rgb_state",
        "robodojo.absolute_ee",
        kind="workflow",
    ),
    "pi05": ModelDefinition(
        "robouse_rsi.integrations.models.pi05:Model",
        ("robocasa",),
        "robocasa.pi05_observation",
        "robocasa.control_vector",
    ),
    "pi05_openpi": ModelDefinition(
        "robouse_rsi.integrations.models.pi05_openpi:Model",
        ("robodojo",),
        "robodojo.rgb_state",
        "robodojo.configured_action",
    ),
    "openwam": ModelDefinition(
        "robouse_rsi.integrations.models.openwam:Model",
        ("robodojo",),
        "robodojo.rgb_state",
        "robodojo.absolute_ee",
    ),
    "robotwin_pi05": ModelDefinition(
        "robouse_rsi.integrations.models.robotwin_pi05:load",
        ("robotwin",),
        "robotwin.pi05",
        "robotwin.joint_vector",
    ),
}


def definition(name):
    try:
        return POLICIES[name]
    except KeyError:
        raise ValueError(f"Unknown model {name!r}; available: {', '.join(POLICIES)}") from None
