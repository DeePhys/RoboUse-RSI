"""Native launch routing, explicit layouts and failure isolation."""

import json
from pathlib import Path

import pytest

from openrsi.config.roboprobe_batch import DEFAULT_MANIFEST, DIMENSIONS, load_manifest
from openrsi.runtime.launch.roboprobe import build_commands, run_batch


def test_native_batch_preserves_explicit_layout_ids(tmp_path):
    manifest = tmp_path / "cases.json"
    manifest.write_text(
        json.dumps(
            {
                "schema_version": "openrsi-roboprobe/v1",
                "tasks": [{"name": "general_pickup", "dimension": "Open", "layouts": [2, 55]}],
            }
        )
    )
    commands = build_commands(
        load_manifest(manifest),
        python="python3",
        data_root=tmp_path,
        output=tmp_path / "runs",
        mode="eef",
        seed=3,
    )
    assert [c[c.index("--layout") + 1] for c in commands] == ["2", "55"]
    assert all(c[1:5] == ["-m", "openrsi.cli.main", "serve", "robodojo"] for c in commands)
    assert all(c[c.index("--rollout") + 1] == "roboprobe_eef" for c in commands)
    assert all("--enable_cameras" in c for c in commands)
    assert all("--max-steps" not in c for c in commands)
    assert all(any("isaacsim.sensors.camera" in item for item in c) for c in commands)
    for command in commands:
        kit_args = next(item for item in command if item.startswith("--kit_args="))
        for setting in (
            "--/app/updateOrder/checkForHydraRenderComplete=1000",
            "--/app/renderer/waitIdle=true",
            "--/app/hydraEngine/waitIdle=true",
        ):
            assert setting in kit_args.split()
    assert all("XPolicyLab" not in " ".join(c) for c in commands)
    assert commands[0][commands[0].index("--seed") + 1] == "3"


@pytest.mark.parametrize("layouts", [[], [0, 0], [-1], [True], [1.5], "0,1"])
def test_manifest_rejects_ambiguous_layouts(layouts, tmp_path):
    path = tmp_path / "bad.json"
    path.write_text(
        json.dumps(
            {
                "schema_version": "openrsi-roboprobe/v1",
                "tasks": [
                    {"name": "general_pickup", "dimension": "Open", "layouts": layouts},
                ],
            }
        )
    )
    with pytest.raises(ValueError, match="layouts"):
        load_manifest(path)


def test_batch_dry_run_needs_no_simulator_or_provider(tmp_path, monkeypatch):
    import openrsi.runtime.launch.roboprobe as launch

    monkeypatch.setattr(launch, "run_process", lambda *a, **kw: pytest.fail("started a process"))
    output = tmp_path / "preview"
    result = run_batch(
        load_manifest(DEFAULT_MANIFEST),
        python="unavailable-python",
        data_root=tmp_path,
        output=output,
        dry_run=True,
    )
    assert result["official_robodojo_2100"] is False
    assert len(result["commands"]) == 1
    assert not output.exists()


def test_batch_stops_at_process_failure_and_records_it(tmp_path, monkeypatch):
    import openrsi.runtime.launch.roboprobe as launch
    from openrsi.config.roboprobe_batch import TaskSpec

    calls = []

    def execute(command, **options):
        calls.append((command, options))
        return 9

    monkeypatch.setattr(launch, "run_process", execute)
    monkeypatch.setenv("ROBODOJO_RUN_ID", "previous-case")
    monkeypatch.delenv("L3_INSPECT_KEEP_ALL_IMAGES", raising=False)
    monkeypatch.delenv("L3_INSPECT_IMAGE_HORIZON", raising=False)
    output = tmp_path / "batch"
    result = run_batch(
        (TaskSpec("general_pickup", "Open", (0, 1)),),
        python="/usr/bin/python3",
        data_root=tmp_path,
        output=output,
    )
    assert result == 9
    assert len(calls) == 1
    assert "ROBODOJO_RUN_ID" not in calls[0][1]["env"]
    assert calls[0][1]["env"]["L3_INSPECT_KEEP_ALL_IMAGES"] == "0"
    assert calls[0][1]["env"]["L3_INSPECT_IMAGE_HORIZON"] == "2"
    assert json.loads((output / "batch.json").read_text())["cases"][0]["returncode"] == 9


def test_batch_refuses_existing_case_artifacts(tmp_path):
    output = tmp_path / "batch"
    case = output / "general_pickup/seed-0-layout-0"
    case.mkdir(parents=True)
    (case / "result.json").write_text("{}")
    with pytest.raises(FileExistsError, match="previous case"):
        run_batch(
            load_manifest(DEFAULT_MANIFEST), python="unavailable", data_root=tmp_path, output=output
        )


def test_batch_preserves_prior_summary_before_starting_process(tmp_path, monkeypatch):
    import openrsi.runtime.launch.roboprobe as launch

    summary = tmp_path / "batch.json"
    summary.write_text('{"cases": [{"returncode": 0}]}')
    monkeypatch.setattr(launch, "run_process", lambda *a, **kw: pytest.fail("started a process"))
    with pytest.raises(FileExistsError, match="previous batch"):
        run_batch(
            load_manifest(DEFAULT_MANIFEST), python="python3", data_root=tmp_path, output=tmp_path
        )
    assert json.loads(summary.read_text()) == {"cases": [{"returncode": 0}]}


def test_batch_resolves_inherited_paths_and_interpreter_before_chdir(tmp_path, monkeypatch):
    import openrsi.runtime.launch.roboprobe as launch

    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("L3_INSPECT_ICL_ROOT", "memories")
    monkeypatch.setenv("L3_INSPECT_PRIOR_TRANSCRIPT", "previous/transcript.json")
    calls = []
    monkeypatch.setattr(
        launch, "run_process", lambda command, **kw: calls.append((command, kw)) or 0
    )
    assert (
        run_batch(
            load_manifest(DEFAULT_MANIFEST),
            python="env/bin/python",
            data_root=tmp_path,
            output=tmp_path / "run",
        )
        == 0
    )
    command, options = calls[0]
    assert command[0] == str(tmp_path / "env/bin/python")
    assert options["env"]["L3_INSPECT_ICL_ROOT"] == str(tmp_path / "memories")
    assert options["env"]["L3_INSPECT_PRIOR_TRANSCRIPT"] == str(
        tmp_path / "previous/transcript.json"
    )


def test_five_dimensions_required_for_lite_total():
    from openrsi.analysis.roboprobe.lite import summarize

    rows = [
        {"task": f"task-{index}", "dimension": dimension, "episodes": 2, "successes": index % 3}
        for index, dimension in enumerate(DIMENSIONS)
    ]
    assert summarize(rows[:-1])["lite_average"] is None
    report = summarize(rows)
    assert report["lite_average"] == pytest.approx(sum(x["successes"] / 2 for x in rows) / 5)
    assert report["official_robodojo_2100"] is False


@pytest.mark.parametrize("mode", ["joint", "eef"])
def test_launch_examples_route_to_native_evaluation(mode):
    from openrsi.config.launch import LaunchConfig

    root = Path(__file__).resolve().parents[1]
    config = LaunchConfig.load(root / f"openrsi/config/launch/roboprobe_{mode}.yaml")
    assert config.command == ("evaluate", "roboprobe")
    assert config.options["mode"] == mode


def test_evaluate_cli_is_registered_and_offline(tmp_path, capsys):
    from openrsi.cli.main import main

    assert (
        main(
            [
                "evaluate",
                "roboprobe",
                "--data-root",
                str(tmp_path),
                "--output",
                str(tmp_path / "runs"),
                "--dry-run",
            ]
        )
        == 0
    )
    assert len(json.loads(capsys.readouterr().out)["commands"]) == 1
