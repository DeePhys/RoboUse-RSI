import importlib.util
import subprocess
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from omegaconf import OmegaConf

from robouse_rsi.evaluation.runners import robodojo as evaluation
from robouse_rsi.integrations.benchmarks.robodojo import factory as adapter
from robouse_rsi.runtime.hosts.kit_args import disable_hang_dialog


@pytest.mark.parametrize("fail", [False, True])
def test_constructor_restores_bindings_and_cwd(tmp_path, monkeypatch, fail):
    original_client = object()
    client = Mock()
    native = SimpleNamespace(WsModelClient=original_client)
    obs_config = {"save_dir": "eval_result/probe"}
    environment = SimpleNamespace(
        save_dir="eval_result/probe",
        _stream_dir="eval_result/probe/stream",
        obs_config=obs_config,
        obs_manager=SimpleNamespace(obs_config=obs_config),
        resume_manifest_path=lambda: "eval_result/probe/resume.json",
    )
    config = OmegaConf.create({"deploy_cfg": {"port": 1234}})
    previous = Path.cwd()

    def construct(**kwargs):
        assert native.WsModelClient is client
        assert Path.cwd() == tmp_path
        assert kwargs["config"].deploy_cfg.policy_server_url == "http://localhost:1234"
        if fail:
            raise RuntimeError("construction failed")
        return environment

    native.create_eval_env = construct
    monkeypatch.setattr(adapter.importlib, "import_module", lambda _: native)
    if fail:
        with pytest.raises(RuntimeError, match="construction failed"):
            adapter.create_environment(
                config=config, app=None, client_factory=client, results_root=tmp_path
            )
    else:
        result = adapter.create_environment(
            config=config, app=None, client_factory=client, results_root=tmp_path
        )
        assert result is environment
        assert result.save_dir == str(tmp_path / "eval_result/probe")
        assert result.obs_manager.obs_config["save_dir"] == result.save_dir
        assert result.resume_manifest_path() == str(tmp_path / "eval_result/probe/resume.json")
        assert result.take_action_batch.__func__ is adapter.take_action_batch
        assert result.get_obs_batch.__func__ is adapter.get_obs_batch
    assert native.WsModelClient is original_client
    assert Path.cwd() == previous
    assert "policy_server_url" not in config.deploy_cfg


def test_assets_configured_explicitly(tmp_path, monkeypatch):
    config = SimpleNamespace(BENCHMARK="RoboDojo")
    monkeypatch.setattr(adapter.importlib, "import_module", lambda _: config)
    adapter.configure_assets(tmp_path)
    assert config.ASSETS_PATH == str(tmp_path / "Assets")
    assert config.OBJECTS_PATH == str(tmp_path / "Assets/Object/RoboDojo")
    assert config.ROBOTS_PATH == str(tmp_path / "Assets/Robots")


def test_owned_rollout_retains_native_evaluator(tmp_path):
    env = SimpleNamespace(model_client=object(), eval_result={"details": {}}, save_dir=tmp_path)
    rollout = Mock(return_value="rollout result")
    env.run_eval = Mock(side_effect=lambda: env.eval_one_episode())
    native = env.run_eval
    evaluation.bind_evaluation(env, rollout)
    assert env.run_eval() == "rollout result"
    rollout.assert_called_once_with(env, env.model_client)
    native.assert_called_once_with()
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("finalized", [False, True])
def test_policy_failure_handling_preserves_original_error(tmp_path, monkeypatch, finalized):
    failure = {"executed_steps": 3, "message": "server failed"}
    env = SimpleNamespace(
        model_client=object(),
        save_dir=tmp_path,
        eval_result={"details": {"old": {"score": 80}}, "score": 20},
        persist_resume_manifest=Mock(),
    )
    error = RuntimeError("server failed")

    def rollout(instance, _client):
        instance._policy_failure = failure
        raise error

    def finalize(instance):
        if finalized:
            instance._scored_policy_failure = failure
        return finalized

    def native_run():
        env.eval_one_episode()
        env.eval_result["details"]["new"] = {"score": 20}

    env.run_eval = native_run
    preserve = Mock()
    monkeypatch.setattr(evaluation, "finalize_policy_failure", finalize)
    monkeypatch.setattr(evaluation, "preserve_failure", preserve)
    evaluation.bind_evaluation(env, rollout)
    if finalized:
        env.run_eval()
        assert env.eval_result["details"]["old"] == {"score": 80}
        assert env.eval_result["details"]["new"]["interrupted"] is True
        assert env.eval_result["details"]["new"]["score"] == 20
        assert (tmp_path / "_policy_error.json").is_file()
        env.persist_resume_manifest.assert_called_once()
        preserve.assert_not_called()
    else:
        with pytest.raises(RuntimeError) as caught:
            env.run_eval()
        assert caught.value is error
        preserve.assert_called_once_with(env)


def test_batch_rollout_selected_explicitly():
    env = SimpleNamespace(model_client=object(), eval_result={"details": {}}, run_eval=Mock())
    single, batch = Mock(), Mock()
    evaluation.bind_evaluation(env, single, batch)
    env.eval_one_episode_batch()
    batch.assert_called_once_with(env, env.model_client)
    single.assert_not_called()


def test_hang_detector_cli_respects_user_setting():
    assert disable_hang_dialog([]) == ["--kit_args=--/app/hangDetector/enabled=false"]
    explicit = ["--kit_args", "--/app/hangDetector/enabled=true"]
    assert disable_hang_dialog(explicit) == explicit
    assert disable_hang_dialog(["--kit_args=--other=true"]) == [
        "--kit_args=--other=true --/app/hangDetector/enabled=false"
    ]


def test_patch_migration_is_idempotent_and_conflicts_are_preflighted(tmp_path):
    root = Path(__file__).resolve().parents[1]
    spec = importlib.util.spec_from_file_location(
        "restore_sources", root / "environment/migrations/restore-benchmark-sources.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    # Real pinned sources and patches; no GPU, download or checkout mutation.
    for relative, name in module.RETIRED:
        patch_text = (root / "environment" / name).read_text()
        patch_path = tmp_path / "environment" / name
        patch_path.parent.mkdir(parents=True, exist_ok=True)
        patch_path.write_text(patch_text)
        for line in patch_text.splitlines():
            if not line.startswith("--- a/"):
                continue
            filename = line.removeprefix("--- a/").split("\t")[0]
            destination = tmp_path / relative / filename
            if destination.exists():
                continue
            content = subprocess.check_output(
                ["git", "-C", str(root / relative), "show", "HEAD:" + filename]
            )
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_bytes(content)
    # Fresh upstream checkouts require no mutation.
    dojo = tmp_path / "third_party/RoboDojo"
    for filename, (upstream, _) in module.SERVICE_FILES.items():
        data = subprocess.check_output(
            ["git", "-C", str(root / "third_party/RoboDojo"), "show", "HEAD:" + filename]
        )
        path = dojo / filename
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        assert module.hashlib.sha256(data).hexdigest() == upstream
    subprocess.run(["git", "init", "--quiet", str(dojo / "third_party/IsaacLab")], check=True)
    subprocess.run(["git", "init", "--quiet", str(dojo)], check=True)
    subprocess.run(["git", "-C", str(dojo), "add", "--", *module.SERVICE_FILES], check=True)
    subprocess.run(
        [
            "git",
            "-C",
            str(dojo),
            "-c",
            "user.name=Test",
            "-c",
            "user.email=test@example.invalid",
            "commit",
            "-qm",
            "Base",
        ],
        check=True,
    )
    assert module.plan(tmp_path) == []
    # Recreate a historical install, applying Sim 6 patches before integration.
    for relative, name in module.RETIRED[1:] + module.RETIRED[:1]:
        subprocess.run(
            ["git", "-C", str(tmp_path / relative), "apply", str(tmp_path / "environment" / name)],
            check=True,
        )
    # A known historical blob is eligible for exact, worktree-only restoration.
    name = next(iter(module.SERVICE_FILES))
    (dojo / name).write_bytes(b"known historical adapter")
    upstream, _ = module.SERVICE_FILES[name]
    with pytest.MonkeyPatch.context() as patch:
        patch.setitem(
            module.SERVICE_FILES,
            name,
            (upstream, module.hashlib.sha256((dojo / name).read_bytes()).hexdigest()),
        )
        upgrade = module.plan(tmp_path)
    assert len(upgrade) == len(module.RETIRED) + 1
    for _, command in upgrade:
        assert "--reverse" in command or "--worktree" in command
        subprocess.run(command, check=True)
    assert module.plan(tmp_path) == []
    target = tmp_path / "third_party/RoboDojo/env/environment/base_env.py"
    target.write_text("conflicting local edits\n")
    with pytest.raises(RuntimeError, match="Conflicting third-party edits"):
        module.plan(tmp_path)
    assert target.read_text() == "conflicting local edits\n"


def test_decodes_legacy_and_marked_robodojo_frames_as_rgb():
    import cv2
    import numpy as np

    from robouse_rsi.integrations.benchmarks.robodojo.image_decoding import decode_image_bit

    rgb = np.full((8, 8, 3), (230, 40, 10), dtype=np.uint8)
    _, legacy = cv2.imencode(".jpg", rgb)
    _, standard = cv2.imencode(".jpg", cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR))
    # Insert a JPEG comment after the encoder's JFIF segment.
    jpeg = standard.tobytes()
    assert jpeg[2:4] == b"\xff\xe0"
    offset = 4 + int.from_bytes(jpeg[4:6], "big")
    marked = jpeg[:offset] + b"\xff\xfe\x00\x0aXPL-RGB1" + jpeg[offset:]

    rows = np.zeros((2, max(len(legacy), len(marked))), dtype=np.uint8)
    rows[0, : len(legacy)] = legacy
    rows[1, : len(marked)] = np.frombuffer(marked, dtype=np.uint8)
    frames = decode_image_bit(rows)
    np.testing.assert_allclose(frames, np.stack([rgb, rgb]), atol=3)
    assert decode_image_bit(rgb) is rgb
