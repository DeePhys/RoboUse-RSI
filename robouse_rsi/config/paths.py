import os
from pathlib import Path

from robouse_rsi.config.integrations.benchmarks import definition
from robouse_rsi.utils.paths import PROJECT_ROOT, external_assets

CODE = PROJECT_ROOT
ICL_PRESETS = CODE / "robouse_rsi/methods/robo_icl/presets"


def icl_preset_path(value, *, base=None):
    """Resolve a preset, including repository paths embedded in saved runs."""
    path = Path(value).expanduser()
    package_path = ICL_PRESETS.relative_to(CODE)
    if path.is_relative_to(package_path):
        return CODE / path
    return path if base is None else base / path


def data_root(value=None):
    return (
        Path(value or os.environ.get("ROBOUSE_RSI_DATA_ROOT", external_assets() / "data/robodojo"))
        .expanduser()
        .resolve()
    )


def results_root(value=None):
    return (
        Path(value or os.environ.get("ROBOUSE_RSI_RESULTS_ROOT", external_assets() / "runs"))
        .expanduser()
        .resolve()
    )


def datasets_root(value=None):
    """Shared, portable training collection; separate from runtime logs/assets."""
    return (
        Path(
            value
            or os.environ.get(
                "ROBOUSE_RSI_DATASET_ROOT", external_assets() / "data/datasets/default"
            )
        )
        .expanduser()
        .resolve()
    )


def benchmark_root(name):
    default = CODE / "third_party" / definition(name).directory
    return Path(os.environ.get(f"{name.upper()}_ROOT", default)).expanduser().resolve()
