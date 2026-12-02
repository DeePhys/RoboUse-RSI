"""Native environment factories, codecs and optional benchmark tools."""

from dataclasses import dataclass, field


@dataclass(frozen=True)
class BenchmarkDefinition:
    directory: str
    environment: str
    codec: str
    import_paths: tuple[str, ...] = ()
    codec_options: dict = field(default_factory=dict)
    tools: str | None = None


BENCHMARKS = {
    "robocasa": BenchmarkDefinition(
        "RoboCasa",
        "robouse_rsi.integrations.benchmarks.robocasa_factory:create_native_environment",
        "robouse_rsi.integrations.benchmarks.codecs.robocasa:RoboCasaCodec",
    ),
    "robodojo": BenchmarkDefinition(
        "RoboDojo",
        "robouse_rsi.integrations.benchmarks.robodojo.factory:create_environment",
        "robouse_rsi.integrations.benchmarks.codecs.robodojo:RoboDojoCodec",
        import_paths=(".", "XPolicyLab"),
    ),
    "robotwin": BenchmarkDefinition(
        "RoboTwin",
        "robouse_rsi.integrations.benchmarks.robotwin:create_environment",
        "robouse_rsi.integrations.benchmarks.codecs.robotwin:RoboTwinCodec",
        import_paths=(".", "description/utils", "envs/curobo/src"),
        codec_options={"action_type": "qpos"},
    ),
    "libero_pro": BenchmarkDefinition(
        "liberopro-reference",
        "robouse_rsi.integrations.benchmarks.libero:LiberoEnvironment",
        "robouse_rsi.integrations.benchmarks.codecs.libero:LiberoCodec",
        tools="robouse_rsi.integrations.benchmarks.control.libero_bridge:LiberoPrimitiveBridge",
    ),
    "libero": BenchmarkDefinition(
        "libero-reference",
        "robouse_rsi.integrations.benchmarks.libero_standard:StandardLiberoEnvironment",
        "robouse_rsi.integrations.benchmarks.libero_standard:StandardLiberoCodec",
        import_paths=(".",),
    ),
}


def definition(name):
    try:
        return BENCHMARKS[name]
    except KeyError:
        raise ValueError(f"Unknown benchmark: {name}; available: {', '.join(BENCHMARKS)}") from None
