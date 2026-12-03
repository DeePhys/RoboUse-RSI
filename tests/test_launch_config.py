import json
import subprocess
import sys
from unittest.mock import patch

import pytest
import yaml

from robouse_rsi.cli.main import main
from robouse_rsi.config.documents import load_mapping
from robouse_rsi.config.method.sections import document_path
from robouse_rsi.config.runtime.launch import LaunchConfig
from robouse_rsi.runtime.launch.configured import run_configured
from robouse_rsi.utils.paths import PROJECT_ROOT


def recipe(tmp_path, data):
    path = tmp_path / "launch.yaml"
    path.write_text(yaml.safe_dump(data, sort_keys=False))
    return path


def test_yaml_and_json_load_same_mapping(tmp_path):
    value = {"command": "icl", "arguments": ["align_blocks"], "options": {"shots": 0}}
    yaml_path = recipe(tmp_path, value)
    json_path = tmp_path / "launch.json"
    json_path.write_text(json.dumps(value))
    assert load_mapping(yaml_path) == load_mapping(json_path)
    assert LaunchConfig.load(yaml_path) == LaunchConfig.load(json_path)


def test_bundled_launch_config_from_external_method(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    filename = "launch/icl_anchored.yaml"
    current = document_path(f"robouse_rsi/recipes/{filename}", tmp_path)
    assert current == PROJECT_ROOT / "robouse_rsi/recipes" / filename
    config = LaunchConfig.load(f"robouse_rsi/recipes/{filename}")
    assert config == LaunchConfig.load(current)
    assert config.arguments == ("align_blocks",)


def test_named_options_overrides_and_lists_preserve_argument_boundaries(tmp_path):
    config = LaunchConfig.load(
        recipe(
            tmp_path,
            {
                "command": ["tools"],
                "arguments": ["move-to"],
                "options": {"xyz": [1, -0.5, 2], "gripper": "close", "unused": False},
            },
        ),
        overrides={"gripper": "$(echo unchanged)"},
    )
    arguments = config.command_arguments()
    assert arguments == [
        "tools",
        "move-to",
        "--xyz",
        "1",
        "-0.5",
        "2",
        "--gripper",
        "$(echo unchanged)",
    ]
    with patch("robouse_rsi.runtime.launch.configured.run_process", return_value=7) as child:
        assert run_configured(config) == 7
    assert child.call_args.args[0][-1] == "$(echo unchanged)"
    assert "shell" not in child.call_args.kwargs


@pytest.mark.parametrize(
    "data",
    [
        {"command": "icl", "unknown": 1},
        {"command": "icl", "version": True},
        {"command": "icl", "arguments": "align_blocks"},
        {"command": "icl", "options": {"action-horizon": 5, "action_horizon": 6}},
        {"command": "icl", "options": {"seed": float("nan")}},
        {"command": "icl", "options": {"gpu": {"nested": 1}}},
        {"command": "icl", "options": {"--seed": 0}},
        {"command": "icl", "options": {"cameras": []}},
    ],
)
def test_invalid_recipe_rejected(tmp_path, data):
    with pytest.raises(ValueError):
        LaunchConfig.load(recipe(tmp_path, data))


def test_unsafe_yaml_tag_is_not_executed(tmp_path):
    path = tmp_path / "unsafe.yaml"
    path.write_text("!!python/object/apply:os.system ['false']")
    with pytest.raises(ValueError, match="Invalid YAML"):
        load_mapping(path)


def test_relative_paths_are_explicit(tmp_path):
    path = recipe(tmp_path, {"command": "summary", "python": "./venv/bin/python", "cwd": "./work"})
    config = LaunchConfig.load(path)
    assert config.python == str(tmp_path / "venv/bin/python")
    assert config.cwd == tmp_path / "work"
    path = recipe(tmp_path, {"command": "summary", "python": "./python"})
    assert LaunchConfig.load(path).python == str(tmp_path / "python")


def test_dry_run_starts_no_process_and_option_override_wins(tmp_path, capsys):
    path = recipe(
        tmp_path,
        {
            "command": "icl",
            "arguments": ["align_blocks"],
            "options": {"shots": 0, "action_horizon": 5},
        },
    )
    with patch("robouse_rsi.runtime.launch.configured.run_process") as child:
        assert (
            main(["launch", "--config", str(path), "--set", "action_horizon=10", "--dry-run"]) == 0
        )
        child.assert_not_called()
    result = json.loads(capsys.readouterr().out)
    assert result["command"][-2:] == ["--action-horizon", "10"]


@pytest.mark.parametrize("command", ["launch", "missing", ["serve", "missing"]])
def test_invalid_route_never_starts_process(tmp_path, command):
    path = recipe(tmp_path, {"command": command})
    with (
        patch("robouse_rsi.runtime.launch.configured.run_process") as child,
        pytest.raises(SystemExit),
    ):
        main(["launch", "--config", str(path)])
    child.assert_not_called()


def test_recipe_executes_real_analysis_command_and_preserves_exit(tmp_path):
    runs = tmp_path / "runs"
    results = runs / "demo/20261104-143052-s0/results.jsonl"
    results.parent.mkdir(parents=True)
    results.write_text('{"control_success":false,"treatment_success":true}\n')
    path = recipe(
        tmp_path, {"command": "summary", "arguments": ["demo"], "options": {"root": str(runs)}}
    )
    result = subprocess.run(
        [sys.executable, "-m", "robouse_rsi.cli.main", "launch", "--config", str(path)],
        cwd=PROJECT_ROOT,
        capture_output=True,
        text=True,
        timeout=10,
    )
    assert result.returncode == 0, result.stderr
    assert "treatment 100.0%" in result.stdout
    path = recipe(tmp_path, {"command": "memory select", "options": {"limit": "not-an-int"}})
    result = subprocess.run(
        [sys.executable, "-m", "robouse_rsi.cli.main", "launch", "--config", str(path)],
        cwd=PROJECT_ROOT,
        capture_output=True,
        text=True,
        timeout=10,
    )
    assert result.returncode == 2
    assert "invalid int value" in result.stderr


def test_cli_previews_yaml_recipe_without_running_simulator():
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "robouse_rsi",
            "launch",
            "--config",
            "robouse_rsi/recipes/launch/icl_anchored.yaml",
            "--dry-run",
        ],
        cwd=PROJECT_ROOT,
        capture_output=True,
        text=True,
        timeout=10,
    )
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["command"][3] == "icl"


def test_yaml_policy_configuration_uses_existing_model_validation(capsys):
    from external_assets import asset_file

    assert (
        main(
            [
                "serve",
                "policy",
                "--config",
                str(asset_file("robouse_rsi/config/models/pi05_robocasa.example.yaml")),
                "--dry-run",
            ]
        )
        == 0
    )
    assert json.loads(capsys.readouterr().out)


def test_default_values_are_loaded_from_config_and_choices_still_validated():
    from robouse_rsi.cli.commands.run import build_icl_parser
    from robouse_rsi.config.runtime.cli_defaults import _defaults

    with patch(
        "robouse_rsi.config.runtime.cli_defaults._defaults",
        return_value={**_defaults(), "run.icl": {**_defaults()["run.icl"], "seed": 73}},
    ):
        args = build_icl_parser().parse_args(["align_blocks", "--shots", "0"])
        assert args.seed == 73
        args = build_icl_parser().parse_args(["align_blocks", "--shots", "0", "--seed", "9"])
        assert args.seed == 9
    with pytest.raises(SystemExit):
        build_icl_parser().parse_args(["align_blocks", "--shots", "3"])
