"""Experiment grouping, collision safety and compatibility with explicit outputs."""

import json
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from types import SimpleNamespace

import pytest

from robouse_rsi.config.experiment import experiment_identity, validate_experiment
from robouse_rsi.runtime.launch.run_paths import configured_output, run_directory


def test_named_run_preview_and_concurrent_allocations(tmp_path):
    identity = experiment_identity(
        {
            "experiment": {
                "benchmark": "robodojo",
                "task": "align_blocks",
                "method": "icl",
                "variant": "anchor25",
                "seed": 0,
            }
        }
    )
    now = datetime(2026, 11, 4, 14, 30, 52)
    expected = tmp_path / "robodojo-align_blocks-icl-anchor25" / "20261104-143052-s0"
    assert run_directory(identity, tmp_path, dry_run=True, now=now) == expected
    assert list(tmp_path.iterdir()) == []
    with ThreadPoolExecutor(max_workers=8) as pool:
        paths = list(pool.map(lambda _: run_directory(identity, tmp_path, now=now), range(8)))
    assert len(set(paths)) == 8 and expected in paths
    assert all(p.is_dir() and p.parent == expected.parent for p in paths)


@pytest.mark.parametrize("name", ["../outside", "foo/bar", "Foo", "", "a" * 121])
def test_invalid_names_rejected(name):
    with pytest.raises(ValueError):
        validate_experiment({"name": name})


def test_identity_from_services_and_explicit_output(tmp_path):
    config = {
        "services": {
            "sim": {"settings": {"name": "libero_pro", "settings": {"task": 2, "seed": 7}}}
        },
        "bindings": {"environment": {"service": "sim"}},
        "method": {"name": "agent"},
        "policies": {"pi05": {}},
    }
    identity = experiment_identity(config)
    assert identity["name"] == "libero_pro-2-tool-policy"
    assert identity["seed"] == 7
    path = tmp_path / "caller-selected"
    assert (
        configured_output(config, SimpleNamespace(output=path, experiment_name="my-study")) == path
    )
    assert not path.exists()
    assert experiment_identity(config)["name"] == "my-study"
    assert experiment_identity({})["seed"] is None


def test_manifest_and_nested_ui_discovery_keep_same_identity(tmp_path):
    from robouse_rsi.evaluation.records.live import LiveExperiments
    from robouse_rsi.runtime.recording import ExperimentRecorder

    spec = {"name": "robodojo-align_blocks-direct", "seed": 2}
    path = run_directory(experiment_identity({"experiment": spec}), tmp_path)
    run = ExperimentRecorder(path, {"experiment": spec, "recording": {"primary": "interactions"}})
    run.episode().finish("completed")
    run.finish("completed")
    run.close()
    before = (path / "manifest.json").read_bytes()
    found = LiveExperiments(tmp_path).discover()
    assert not found["errors"] and len(found["runs"]) == 1
    manifest = found["runs"][0]["manifest"]
    assert manifest["name"] == spec["name"]
    assert manifest["run_label"] == path.name
    assert manifest["experiment"]["seed"] == 2
    assert (path / "manifest.json").read_bytes() == before
    # Metadata from before the naming contract is not an experiment entry.
    manifest.pop("experiment")
    manifest.pop("run_label")
    manifest["name"] = "old_flat_name"
    (path / "manifest.json").write_text(json.dumps(manifest))
    assert LiveExperiments(tmp_path).discover()["runs"] == []
    with pytest.raises(ValueError, match="naming metadata"):
        LiveExperiments(path).run(".")


def test_icl_preview_uses_anchor_interval_not_memory_capacity(monkeypatch, tmp_path, capsys):
    from robouse_rsi.cli.commands.run import build_icl_parser
    from robouse_rsi.runtime.launch import icl as icl_run

    profile, layout = tmp_path / "profile.json", tmp_path / "layout.json"
    profile.write_text("{}")
    layout.write_text("{}")
    config = {"predict_horizon": 10, "execute_horizon": 10, "live_anchor_interval": 25}
    monkeypatch.setattr(icl_run, "load_profile", lambda _: {})
    monkeypatch.setattr(
        icl_run, "check", lambda *a, **k: ({}, "align_blocks", config, None, layout)
    )
    monkeypatch.setattr(icl_run, "asset_preflight", lambda *a: {})
    monkeypatch.setattr(icl_run, "verify_submodules", lambda: {})
    args = build_icl_parser().parse_args(
        [
            "align_blocks",
            "--shots",
            "0",
            "--memory-strategy",
            "anchored",
            "--memory-capacity",
            "8",
            "--harness-profile",
            str(profile),
            "--sim-python",
            sys.executable,
            "--policy-python",
            sys.executable,
            "--results-root",
            str(tmp_path / "runs"),
            "--dry-run",
        ]
    )
    assert icl_run.run_from_options(args) == 0
    record = json.loads(capsys.readouterr().out)
    assert record["experiment"]["variant"] == "anchor25"
    assert "/robodojo-align_blocks-icl-anchor25/" in record["output"]
    assert record["output"].endswith("-s0")
    assert not (tmp_path / "runs").exists()
    assert record["harness"]["execute_horizon"] == 10


def test_icl_dry_run_serializes_explicit_reference_without_launching(monkeypatch, tmp_path, capsys):
    from pathlib import Path
    from unittest.mock import patch

    from robouse_rsi.cli.commands.run import icl
    from robouse_rsi.runtime.launch import icl as icl_run

    profile, layout = tmp_path / "profile.json", tmp_path / "layout.json"
    profile.write_text("{}")
    layout.write_text("{}")
    reference = tmp_path / "expert reference"
    reference.mkdir()
    config = {"predict_horizon": 10, "execute_horizon": 10, "live_anchor_interval": 25}

    def check(*args, **kwargs):
        # Exercise argparse's actual Path contract, not a pre-normalized fixture.
        assert isinstance(kwargs["reference"], Path)
        assert kwargs["reference"] == reference
        return {}, "align_blocks", config, reference, layout

    monkeypatch.setattr(icl_run, "load_profile", lambda _: {})
    monkeypatch.setattr(icl_run, "check", check)
    monkeypatch.setattr(icl_run, "asset_preflight", lambda *a: {})
    monkeypatch.setattr(icl_run, "verify_submodules", lambda: {})
    with (
        patch.object(icl_run.socket, "socket") as socket_factory,
        patch.object(icl_run.subprocess, "Popen") as child,
        patch.object(icl_run, "acquire_gpu_slot") as gpu,
    ):
        socket_factory.return_value.__enter__.return_value.getsockname.return_value = (
            "127.0.0.1",
            19000,
        )
        assert (
            icl(
                [
                    "align_blocks",
                    "--shots",
                    "1",
                    "--provider",
                    "codex",
                    "--harness-profile",
                    str(profile),
                    "--reference",
                    str(reference),
                    "--sim-python",
                    sys.executable,
                    "--policy-python",
                    sys.executable,
                    "--results-root",
                    str(tmp_path / "runs"),
                    "--dry-run",
                ]
            )
            == 0
        )
        child.assert_not_called()
        gpu.assert_not_called()
    record = json.loads(capsys.readouterr().out)
    assert record["arguments"]["reference"] == str(reference)
    assert record["demo_manifest"] == str(reference / "train_reference_bundle.json")
    assert record["arguments"]["shots"] == 1
    assert record["harness"]["execute_horizon"] == 10
    assert not (tmp_path / "runs").exists()


def test_paired_summary_only_reads_current_run_directories(tmp_path):
    from robouse_rsi.evaluation.comparison.paired import summarize

    for relative in ("runs_old_pi05", "robocasa-pick-supervised-policy/20261104-143052-s0"):
        directory = tmp_path / relative
        directory.mkdir(parents=True)
        (directory / "results.jsonl").write_text(
            '{"control_success": false, "treatment_success": true}\n'
        )
    assert len(summarize(tmp_path)) == 1
    assert "100.0%" in summarize(tmp_path, "20261104-143052-s0")[0]
    assert len(summarize(tmp_path, "robocasa-pick-supervised-policy")) == 1
    assert "no results yet" in summarize(tmp_path, "old")[0]


def test_allocator_does_not_retry_forever_on_invalid_parent(tmp_path):
    identity = experiment_identity({"experiment": {"name": "blocked-parent"}})
    (tmp_path / "blocked-parent").write_text("not a directory")
    with pytest.raises(OSError):
        run_directory(identity, tmp_path)
