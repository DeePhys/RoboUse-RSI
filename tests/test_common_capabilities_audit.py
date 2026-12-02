"""C01-C30 audit additions: observable contracts and explicit current limits.

Tests named ``current_limit`` document a reproduced gap, not acceptance of the
corresponding complete feature. The validation report distinguishes these.
"""

import json
import sys
from pathlib import Path
from unittest.mock import Mock

import numpy as np
import pytest

from robouse_rsi.core.services import ServiceSpec


def test_c01_legacy_policy_rejects_missing_weights_before_spawn(tmp_path, monkeypatch):
    from robouse_rsi.integrations.models.http import LocalPi05Adapter

    spawn = Mock()
    monkeypatch.setattr("subprocess.Popen", spawn)
    with pytest.raises(ValueError, match="weights directory"):
        LocalPi05Adapter(
            ServiceSpec(
                "local_pi05",
                {
                    "weights": str(tmp_path / "missing"),
                    "python": sys.executable,
                    "port": 19391,
                    "log": str(tmp_path / "model.log"),
                },
            )
        )
    spawn.assert_not_called()


def test_c01_generic_policy_rejects_missing_weights_before_spawn(tmp_path, monkeypatch):
    from robouse_rsi.integrations.models.service import LocalPolicyAdapter

    class SpawnReached(Exception):
        pass

    spawn = Mock(side_effect=SpawnReached)
    monkeypatch.setattr("subprocess.Popen", spawn)
    adapter = LocalPolicyAdapter(
        ServiceSpec(
            "local_policy",
            {
                "model": "pi05_rlinf",
                "benchmark": "robodojo",
                "model_settings": {"weights": str(tmp_path / "missing")},
                "python": sys.executable,
                "port": 19392,
                "log": str(tmp_path / "model.log"),
            },
        )
    )
    with pytest.raises(FileNotFoundError):
        adapter.start()
    spawn.assert_not_called()
    assert adapter._config_path is None and adapter.log is None


def test_c06_absent_and_partial_usage_are_not_fabricated():
    from robouse_rsi.evaluation.metrics.token_usage import normalize_usage, usage_metrics

    assert normalize_usage({}) is None
    assert normalize_usage(None) is None
    assert normalize_usage({"input_tokens": 0}) == {"input_tokens": 0}
    assert normalize_usage({"output_tokens": 7}) == {"output_tokens": 7}
    assert usage_metrics([]) == {"usage_observations": 0}


def test_c08_codec_camera_identity_and_rgb_do_not_depend_on_mapping_order():
    from types import SimpleNamespace

    from robouse_rsi.integrations.benchmarks.codecs.libero import LiberoCodec

    red = np.zeros((4, 6, 3), dtype=np.uint8)
    blue = red.copy()
    red[:, :, 0] = 255
    blue[:, :, 2] = 255
    raw = {
        "wrist_images": blue,
        "states": np.arange(8),
        "task_descriptions": "audit",
        "main_images": red,
        "oracle": "hidden",
    }
    obs = LiberoCodec().observe(SimpleNamespace(observation=raw, steps=2, max_steps=10))
    assert list(obs.images) == ["overview", "wrist"]
    assert obs.images["overview"][0, 0].tolist() == [255, 0, 0]
    assert obs.images["wrist"][0, 0].tolist() == [0, 0, 255]
    assert obs.images["overview"].flags.c_contiguous
    assert obs.step == 2 and "oracle" not in obs.robot_state and "oracle" not in obs.metadata


class AuditExecutor:
    def validate(self, config):
        pass

    def run(self, config, directory, *, reset, cancel):
        if config.get("fail"):
            raise OSError("fixture simulator disconnected")
        return {"success": False}


def campaign_config():
    return {"stages": [{"name": "scene", "executor": "fixture", "config": {}}]}


def test_c21_unknown_executor_fails_before_creating_output(tmp_path):
    from robouse_rsi.orchestration.campaign.runner import CampaignRunner

    config = campaign_config()
    config["stages"][0]["executor"] = "audit_unknown_executor"
    with pytest.raises(ValueError, match="Unknown or ambiguous"):
        CampaignRunner(config, tmp_path / "absent")
    assert not (tmp_path / "absent").exists()


def test_c22_current_limit_post_freeze_sampler_is_not_a_supported_stage():
    from robouse_rsi.config.campaign import validate_campaign

    config = campaign_config()
    config["stages"][0]["sampler"] = {"after_freeze": True, "count": 2}
    with pytest.raises(ValueError, match="Unknown trial stage fields"):
        validate_campaign(config)


def test_c27_failed_trial_preserves_unscored_outcome(tmp_path):
    from robouse_rsi.orchestration.campaign.runner import CampaignRunner

    config = campaign_config()
    config["stages"][0]["config"]["fail"] = True
    with pytest.raises(OSError, match="disconnected"):
        CampaignRunner(config, tmp_path / "run", executors={"fixture": AuditExecutor()}).run()
    report = json.loads((tmp_path / "run/campaign.json").read_text())
    assert report["status"] == "error" and report["error_type"] == "OSError"
    assert len(report["trials"]) == 1
    trial = report["trials"][0]
    assert trial["status"] == "error" and trial["success"] is None
    assert trial["result"]["error_type"] == "OSError"
    assert json.loads((Path(trial["directory"]) / "trial-result.json").read_text()) == trial
    assert "active" not in report  # Final parent report loses the active stage identity.
    assert "evaluation" not in report


def test_c22_current_limit_existing_campaign_cannot_resume(tmp_path):
    from robouse_rsi.orchestration.campaign.runner import CampaignRunner

    config = campaign_config()
    CampaignRunner(config, tmp_path / "run", executors={"fixture": AuditExecutor()}).run()
    with pytest.raises(FileExistsError, match="resume is not supported"):
        CampaignRunner(config, tmp_path / "run", executors={"fixture": AuditExecutor()}).run()


def test_c30_new_trials_are_discoverable_but_parent_is_not_a_run(tmp_path):
    from robouse_rsi.evaluation.records.live import LiveExperiments
    from robouse_rsi.runtime.recording import ExperimentRecorder

    parent = tmp_path / "campaign"
    parent.mkdir()
    (parent / "campaign.json").write_text(json.dumps({"status": "running"}))
    live = LiveExperiments(parent)
    assert live.discover()["runs"] == []
    recorders = []
    try:
        for name in ["first", "second"]:
            recorder = ExperimentRecorder(
                parent / "trials" / name, {"recording": {"primary": "logs"}}
            )
            recorders.append(recorder)
            episode = recorder.episode()
            episode.event("runtime", "audit.progress", data={"stage": name})
            discovered = live.discover()
            assert len(discovered["runs"]) == len(recorders) and not discovered["errors"]
            snapshot = live.snapshot(f"trials/{name}")
            assert any(row["event"] == "audit.progress" for row in snapshot["events"])
            episode.finish("completed")
            recorder.finish("completed")
        assert {r["key"] for r in live.discover()["runs"]} == {"trials/first", "trials/second"}
        with pytest.raises(ValueError, match="manifest"):
            live.run(".")
    finally:
        for recorder in recorders:
            recorder.close()


def test_c25_five_frames_three_cameras_and_zero_step_calls(tmp_path):
    """Exercise the real LeRobot writer with explicit synthetic sensor fixtures."""
    import pyarrow.parquet as pq

    from robouse_rsi.evaluation.records.dataset_paths import dataset_directory
    from robouse_rsi.runtime.recording import ExperimentRecorder

    run = ExperimentRecorder(tmp_path / "run", {"recording": {"primary": "both"}})
    ep = run.episode()
    for step in range(5):
        before = {
            "step": step,
            "instruction": "synthetic acceptance fixture",
            "robot_state": {"joints": [step, step + 1]},
            "images": {
                name: np.full((16, 16, 3), step * 30 + i * 10, dtype=np.uint8)
                for i, name in enumerate(["head", "left", "right"])
            },
        }
        after = {**before, "step": step + 1, "robot_state": {"joints": [step + 1, step + 2]}}
        ep.event(
            "benchmark",
            "robot.transition",
            data={
                "observation": before,
                "action": [step * 0.1, 0.2],
                "next_observation": after,
                "fps": 25,
                "action_schema": {"interface": "acceptance-fixture", "action_type": "joint"},
            },
        )
    for _ in range(2):
        ep.call("benchmark", "execute", lambda: {"executed": 0}, {"actions": []})
    ep.finish("completed", verdict={"success": False})
    run.finish("completed")
    run.close()
    manifest = json.loads((run.root / "manifest.json").read_text())
    segment = manifest["datasets"]["episode_000"]["robot"][0]
    assert segment["frames"] == 5
    folder = dataset_directory(run.root) / segment["path"]
    info = json.loads((folder / "meta/info.json").read_text())
    assert info["codebase_version"] == "v3.0" and info["fps"] == 25
    videos = list((folder / "videos").rglob("*.mp4"))
    assert len(videos) == 3
    table = pq.read_table(folder / "data/chunk-000/file-000.parquet")
    assert table.num_rows == 5
    assert table["action"].to_pylist() == [
        [pytest.approx(i * 0.1), pytest.approx(0.2)] for i in range(5)
    ]
    assert table["timestamp"].to_pylist() == pytest.approx([i / 25 for i in range(5)])


def test_c25_libero_recording_uses_explicit_control_frequency():
    from robouse_rsi.integrations.benchmarks.libero import LiberoEnvironment
    from robouse_rsi.integrations.benchmarks.recording import control_frequency

    # Uninitialized environments must not fabricate a frequency.
    env = LiberoEnvironment.__new__(LiberoEnvironment)
    assert control_frequency(env, {"states": np.zeros(8)}) is None
    env.control_freq = 17.0
    assert control_frequency(env, {"states": np.zeros(8)}) == 17.0
