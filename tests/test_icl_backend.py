"""Reproduction routing must preserve official semantics and reject silent overrides."""

from unittest.mock import patch

import pytest

from robouse_rsi.cli.dispatch import run
from robouse_rsi.config import icl_arguments as icl
from robouse_rsi.config.pipeline import PipelineConfig
from robouse_rsi.utils.paths import PROJECT_ROOT


def profile():
    return PipelineConfig.load(PROJECT_ROOT / "robouse_rsi/config/profiles/icl_one_shot.json")


def test_config_routes_to_official_backend_without_legacy_driver():
    path = str(PROJECT_ROOT / "robouse_rsi/config/profiles/icl_one_shot.json")
    with (
        patch("robouse_rsi.cli.run_commands.icl", return_value=7) as launch,
        patch("robouse_rsi.runtime.launch.commands.run_process") as old,
    ):
        assert run("run", ["--config", path, "--dry-run"]) == 7
    old.assert_not_called()
    assert launch.call_args.args[0][:3] == ["deposit_coin", "--shots", "1"]
    assert launch.call_args.args[0][-1] == "--dry-run"


@pytest.mark.parametrize(
    "section,key,value",
    [
        ("memory", "capacity", 0),
        ("memory", "strategy", "recent"),
        ("monitor", "mode", "active"),
        ("intervention", "enabled", True),
        ("run", "lanes", 2),
        ("context", "shots", True),
    ],
)
def test_nonpaper_configuration_cannot_be_silently_ignored(section, key, value):
    config = profile()
    getattr(config, section)[key] = value
    with pytest.raises(ValueError):
        icl.config_arguments(config)


def test_reject_config_cli_overrides():
    path = str(PROJECT_ROOT / "robouse_rsi/config/profiles/icl_one_shot.json")
    with pytest.raises(ValueError, match="execution-mode"):
        run("run", ["--config", path, "--shots", "0"])


def test_anchor_capacity_is_configurable_not_a_paper_constraint():
    config = profile()
    config.memory["capacity"] = 13
    arguments = icl.config_arguments(config)
    assert arguments[arguments.index("--memory-capacity") + 1] == "13"
