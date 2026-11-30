"""Named Spotter conditions reach the existing launcher without model calls."""

import json
import os
import shlex
import shutil
import subprocess
from pathlib import Path

import pytest

from robouse_rsi.cli.run_commands import supervise
from robouse_rsi.config.runtime import Settings
from robouse_rsi.config.supervision import SPOTTER_PRESETS, SupervisionConfig, spotter_preset
from robouse_rsi.orchestration.supervision.supervisor import SupervisorLoop

ROOT = Path(__file__).resolve().parents[1]
FAMILIES = ("pi05", "cosmos", "robotwin")


@pytest.fixture(autouse=True)
def clean_algorithm_environment(monkeypatch):
    for family in FAMILIES:
        for name in SPOTTER_PRESETS:
            for key in spotter_preset(name, family).environment():
                monkeypatch.delenv(key, raising=False)


@pytest.mark.parametrize("family", FAMILIES)
@pytest.mark.parametrize("name", SPOTTER_PRESETS)
def test_preset_reaches_actual_shell_launcher(name, family):
    preset = spotter_preset(name, family)
    settings = Settings(
        family=family,
        engine=preset.engine,
        model=preset.model,
        one_shot=preset.one_shot,
        environment=preset.environment(),
    )
    loop = SupervisorLoop(settings, supervision=preset.supervision)
    result = subprocess.run(
        loop.command(dry_run=True),
        env=loop.environment(),
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=10,
    )
    assert result.returncode == 0, result.stderr
    command = next(line for line in result.stdout.splitlines() if line.startswith("env "))
    emitted = dict(item.split("=", 1) for item in shlex.split(command)[1:] if "=" in item)
    effective = {**loop.environment(), **emitted}
    assert effective["ASYNC_SCREEN"] == "0"
    assert effective["ALLOW_RESET"] == effective["MAX_RESETS"] == "0"
    assert effective["STEP_BUDGET_SCALE"] == "1.8"
    assert effective["FEWSHOT"] == str(int(name.endswith("one-shot")))
    assert effective["SCREEN"] == ("0" if name == "gpt-no-screen" else "1")
    if name.startswith("qwen-"):
        assert effective["ENGINE"] == "qwen"
        assert effective["MODEL"] == "qwen38"
        assert effective["QWEN_REPAIR_THINK"] == "0"
    else:
        assert effective["ENGINE"] == "api"
        assert effective["MODEL"] == "gpt-6-astra"
    if name == "qwen-short":
        assert effective["TEL_CHUNKS"] == effective["QWEN_KEEP_TURNS"] == "3"
        assert effective["COMPACT_AT"] == "22000"
        assert effective["MAX_INTERVENTIONS"] == "3"
        assert effective["SCREEN_CONFIRM2"] == "0"
        assert effective["WINDOW"] == "2"
        if family == "robotwin":
            assert effective["RT_TEL_CHUNKS"] == "3"
    else:
        expected = {
            "pi05": ("1", "10", "20", "110000", "8"),
            "cosmos": ("2", "40", "20", "110000", "8"),
            "robotwin": ("2", "10", "10", "40000", "5"),
        }[family]
        assert (
            tuple(
                effective[key]
                for key in (
                    "WINDOW",
                    "TEL_CHUNKS",
                    "QWEN_KEEP_TURNS",
                    "COMPACT_AT",
                    "MAX_INTERVENTIONS",
                )
            )
            == expected
        )
        assert effective["SCREEN_CONFIRM2"] == "1"
    if preset.one_shot:
        assert effective["FEWSHOT_STRICT"] == "1"
        assert effective["FEWSHOT_ALLOW_MISSING"] == "0"


@pytest.fixture
def captured_loop(monkeypatch):
    captured = {}

    class CapturedLoop:
        def __init__(self, settings, *, supervision):
            captured.update(settings=settings, supervision=supervision)

        def run(self, *, dry_run=False):
            captured["dry_run"] = dry_run
            return subprocess.CompletedProcess([], 0)

        def preflight(self):
            return {"ok": True, "checks": []}

    monkeypatch.setattr(
        "robouse_rsi.orchestration.supervision.supervisor.SupervisorLoop", CapturedLoop
    )
    return captured


@pytest.mark.parametrize("name", SPOTTER_PRESETS)
def test_cli_selects_condition_and_separate_run_name(name, captured_loop):
    assert supervise(["pi05", "OpenSingleDoor:500:0", "--preset", name, "--dry-run"]) == 0
    settings = captured_loop["settings"]
    expected = spotter_preset(name, "pi05")
    assert settings.engine == expected.engine
    assert settings.model == expected.model
    assert settings.one_shot == expected.one_shot
    assert captured_loop["supervision"] == expected.supervision
    assert settings.experiment_name == f"pi05_{name}_opensingledoor_500_0"
    assert ("--one-shot" in settings.run_args()) == expected.one_shot


def test_cli_without_preset_keeps_existing_defaults(captured_loop):
    assert supervise(["pi05", "--dry-run"]) == 0
    assert captured_loop["supervision"] == SupervisionConfig()
    assert captured_loop["settings"].experiment_name is None
    assert not captured_loop["settings"].one_shot


@pytest.mark.parametrize(
    "options",
    [
        ["--execution", "bounded"],
        ["--engine", "codex"],
        ["--no-screen"],
        ["--model", "different-model"],
        ["--one-shot"],
        ["--confirm-windows", "2"],
        ["--max-interventions", "8"],
        ["--learn"],
    ],
)
def test_explicit_conflicting_cli_options_fail_before_launch(options, captured_loop, capsys):
    with pytest.raises(SystemExit) as error:
        supervise(["pi05", "--preset", "qwen-short", *options])
    assert error.value.code == 2
    assert "conflicts with --preset qwen-short" in capsys.readouterr().err
    assert not captured_loop


def test_matching_cli_overrides_are_accepted(captured_loop):
    assert (
        supervise(
            [
                "pi05",
                "--preset",
                "gpt-no-screen",
                "--engine",
                "api",
                "--no-screen",
                "--execution",
                "sync",
                "--experiment-name",
                "explicit_name",
                "--dry-run",
            ]
        )
        == 0
    )
    assert captured_loop["settings"].experiment_name == "explicit_name"


def test_preset_conflicting_environment_is_reported(monkeypatch, captured_loop, capsys):
    monkeypatch.setenv("QWEN_KEEP_TURNS", "99")
    with pytest.raises(SystemExit):
        supervise(["pi05", "--preset", "qwen-full"])
    assert "QWEN_KEEP_TURNS" in capsys.readouterr().err
    assert not captured_loop


def test_preset_preflight_shows_effective_condition(captured_loop, capsys):
    assert supervise(["pi05", "--preset", "gpt-no-screen", "--preflight"]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["preset"] == "gpt-no-screen"
    assert report["preset_environment"]["SCREEN"] == "0"


@pytest.mark.parametrize("config", ["export SCREEN=0\n", "unset QWEN_KEEP_TURNS\n"])
@pytest.mark.parametrize("directory", ["environment", "robouse_rsi/config"])
def test_machine_config_cannot_silently_change_preset(config, directory, tmp_path):
    launch = tmp_path / "robouse_rsi/runtime/launch"
    launch.mkdir(parents=True)
    for filename in ("supervision.sh", "children.sh"):
        shutil.copy2(ROOT / "robouse_rsi/runtime/launch" / filename, launch / filename)
    settings_dir = tmp_path / directory
    settings_dir.mkdir()
    (settings_dir / "env.sh").write_text(config)
    environment = {
        **os.environ,
        **spotter_preset("qwen-full", "pi05").environment(),
        "PYTHONPATH": str(ROOT),
    }
    result = subprocess.run(
        ["bash", str(launch / "supervision.sh"), "run", "pi05", "smoke"],
        env=environment,
        capture_output=True,
        text=True,
        timeout=10,
    )
    assert result.returncode != 0
    assert "Spotter preset changed by environment configuration" in result.stderr
    assert not (tmp_path / "runs").exists()
