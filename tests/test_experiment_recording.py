import base64
import hashlib
import json
import multiprocessing
import subprocess
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from robouse_rsi.core.recording import record_evidence
from robouse_rsi.core.services import RoleBinding, ServiceSpec
from robouse_rsi.evaluation.records.experiments import events, resolve_artifact
from robouse_rsi.integrations.registry import AdapterRegistry
from robouse_rsi.runtime.recording import ExperimentRecorder
from robouse_rsi.runtime.services import ServiceRuntime
from robouse_rsi.runtime.services.objects import ObjectAdapter


@pytest.mark.parametrize(
    ("mode", "capture"),
    [("standard", False), ("debug", False), ("replay", False), ("standard", True)],
)
def test_source_capture_and_credentials(tmp_path, monkeypatch, mode, capture):
    project = tmp_path / "project"
    environment = project / "environment"
    environment.mkdir(parents=True)
    path = environment / "example.yaml"
    sentinel = "synthetic-recording-marker"
    path.write_text(f"password: {sentinel}\n")
    removed = environment / "removed.yaml"
    removed.write_text(f"password: {sentinel}\n")

    def git(*args):
        subprocess.run(["git", *args], cwd=project, check=True, capture_output=True)

    git("init", "-q")
    git("add", ".")
    git("-c", "user.name=Test", "-c", "user.email=test@example.invalid", "commit", "-qm", "fixture")
    monkeypatch.setattr("robouse_rsi.utils.paths.PROJECT_ROOT", project)

    removed.unlink()
    path.write_text("model: changed\n")
    (environment / "private.yaml").write_text(f'OPENAI_API_KEY: "{sentinel}"\n')
    external = tmp_path / "external.md"
    external.write_text(sentinel)
    (environment / "link.md").symlink_to(external)
    recording = {"capture_source": True} if capture else {}
    run = ExperimentRecorder(
        tmp_path / "run",
        {
            "recording": recording,
            "service": {"OPENAI_API_KEY": sentinel, "HF_TOKEN": sentinel, "clientSecret": sentinel},
            "input_tokens": 321,
        },
        mode=mode,
        metadata={"message": f"request failed; api_key={sentinel}"},
    )
    saved = json.loads((run.root / "manifest.json").read_text())
    files = saved["code"]["files"]
    assert saved["code"]["dirty"] and saved["code"]["commit"]
    assert (
        files["environment/example.yaml"]["sha256"] == hashlib.sha256(path.read_bytes()).hexdigest()
    )
    assert files["environment/removed.yaml"] == {"status": "D"}
    assert files["environment/link.md"] == {"status": "??"}
    safe = files["environment/example.yaml"]
    if capture:
        assert (run.root / safe["source_ref"]["artifact_ref"]).read_bytes() == path.read_bytes()
        assert files["environment/private.yaml"]["source_omitted"] == "credential pattern"
    else:
        assert "source_ref" not in safe
        assert not list(run.root.rglob("*.patch"))
        assert not list(run.root.rglob("source-*.txt"))
    assert "input_tokens: 321" in (run.root / "config.yaml").read_text()
    assert all(sentinel.encode() not in f.read_bytes() for f in run.root.rglob("*") if f.is_file())


def test_exact_order_images_and_shared_history_are_portable(tmp_path):
    run = ExperimentRecorder(tmp_path / "run", {"api_key": "do-not-save", "model": "local"})
    episode = run.episode()
    text = "fixed prompt / " * 100
    image = "data:image/png;base64," + base64.b64encode(b"test-image-bytes").decode()
    request = {
        "messages": [
            {"role": "user", "content": [text, image]},
            {"role": "tool", "content": "<TRAJECTORY_GAP start=10 end=25>"},
        ]
    }
    reference = run.blob(request)
    episode.call("llm", "generate", lambda: {"result": "ok"}, request, role="planner")
    episode.call("llm", "generate", lambda: {"result": "ok"}, request, role="screen")
    episode.finish(
        "environment_terminal", verdict={"success": True, "steps": 6}, source="test_benchmark"
    )
    run.finish("completed")
    assert resolve_artifact(run.root, reference) == request
    assert reference["messages"][0]["content"][0] == text
    assert not (run.root / "artifacts/text").exists()
    assert "do-not-save" not in (run.root / "config.yaml").read_text()
    assert json.loads((run.root / "result.json").read_text())["metrics"]["control_steps"] == 6
    # Moving the whole run does not invalidate any evidence.
    destination = tmp_path / "moved"
    run.root.rename(destination)
    assert resolve_artifact(destination, reference) == request


def test_roles_sessions_parent_links_and_failures(tmp_path):
    run = ExperimentRecorder(tmp_path / "run")
    episode = run.episode()
    registry = AdapterRegistry()

    def generate(payload, **kwargs):
        record_evidence("llm", "request.submitted", body=payload, visibility="public_http_body")
        if payload == "fail":
            raise RuntimeError("private exception body")
        record_evidence("llm", "response.received", usage={"input_tokens": 10, "output_tokens": 2})
        return {"ok": True}

    registry.register("fake", lambda _: ObjectAdapter({"generate": generate}))
    with ServiceRuntime(
        {"shared": ServiceSpec("fake", {"model": "test"})},
        {name: RoleBinding("shared", ("generate",)) for name in ("planner", "screen")},
        registry,
        recorder=episode,
    ) as services:
        with episode.scope("decision_004"):
            services.role("planner", session="planning").call("input")
        with pytest.raises(RuntimeError):
            services.role("screen", session="screening").call("fail")
    episode.finish("error")
    run.finish("error")
    rows = events(run.root, category="llm", resolve=True)
    start = next(r for r in rows if r["event"] == "call.started")
    assert start["role"] == "planner" and start["parent_operation_id"] == "decision_004"
    assert start["data"]["session_id"] == "planning"
    assert any(r["role"] == "screen" and r["event"] == "call.failed" for r in rows)
    assert "private exception body" not in json.dumps(rows)
    assert json.loads((episode.directory / "result.json").read_text())["task"]["success"] is None
    assert json.loads((run.root / "result.json").read_text())["execution"]["status"] == "error"


def _child_record(root, index):
    recorder = ExperimentRecorder(root, attach=True).episode("episode_000")
    for count in range(10):
        recorder.event("runtime", "worker.tick", data={"worker": index, "count": count})


def test_process_and_thread_events_have_unique_monotonic_sequence(tmp_path):
    run = ExperimentRecorder(tmp_path / "run")
    episode = run.episode()
    context = multiprocessing.get_context("spawn")
    processes = [context.Process(target=_child_record, args=(str(run.root), i)) for i in range(2)]
    for process in processes:
        process.start()
    with ThreadPoolExecutor(max_workers=3) as pool:
        list(pool.map(lambda i: episode.event("llm", "tick", data={"index": i}), range(15)))
    for process in processes:
        process.join(timeout=20)
        assert process.exitcode == 0
    rows = events(run.root)
    assert len(rows) == 36
    assert len({r["event_id"] for r in rows}) == 36
    assert [r["sequence"] for r in rows] == list(range(1, 37))
    from robouse_rsi.evaluation.records.interaction_records import read_interaction

    for category in ("runtime", "llm"):
        saved = [
            r for p in (episode.directory / category).glob("*.json") for r in read_interaction(p)
        ]
        assert sorted(saved, key=lambda r: r["sequence"]) == events(run.root, category=category)
    assert not list(episode.directory.glob("*.jsonl"))
    assert not list(episode.directory.glob("*.formatted.json"))


def test_arrays_integrity_and_reference_escape(tmp_path):
    run = ExperimentRecorder(tmp_path / "run")
    arrays = {
        "rgb": np.arange(60, dtype=np.uint8).reshape(4, 5, 3),
        "depth": np.arange(20, dtype=np.float32).reshape(4, 5),
    }
    ref = run.blob(arrays)
    recovered = resolve_artifact(run.root, ref)
    for name in arrays:
        np.testing.assert_array_equal(arrays[name], recovered[name])
    with pytest.raises(ValueError, match="leaves"):
        resolve_artifact(run.root, {"artifact_ref": "../secret", "sha256": "x"})
    (run.root / ref["rgb"]["artifact_ref"]).write_text("corrupted")
    with pytest.raises(ValueError, match="digest"):
        resolve_artifact(run.root, ref)


def test_interruption_retains_started_call_and_unknown_score(tmp_path):
    run = ExperimentRecorder(tmp_path / "run")
    episode = run.episode()

    def interrupt():
        raise KeyboardInterrupt()

    with pytest.raises(KeyboardInterrupt):
        episode.call("benchmark", "reset", interrupt)
    episode.finish("interrupted")
    run.finish("interrupted")
    rows = events(run.root, category="benchmark")
    assert [r["event"] for r in rows] == ["call.started", "call.failed"]
    result = json.loads((run.root / "result.json").read_text())
    assert result["task"]["success"] is None
    assert result["execution"]["status"] == "interrupted"


def test_default_workspace_is_temporary_and_debug_is_retained(tmp_path):
    for mode in ("standard", "debug"):
        run = ExperimentRecorder(tmp_path / mode, mode=mode)
        work = run.episode().workspace
        (work / "sdk.jsonl").write_text("raw transport")
        run.close()
        assert work.exists() is (mode == "debug")


def test_native_evaluation_adapter_keeps_products_and_uses_real_scores(tmp_path):
    from robouse_rsi.evaluation.runners.recording import run_recorded_evaluation

    @dataclass
    class Config:
        output_dir: Path

    class Env:
        def reset(self):
            return {"state": [0]}

        def step(self, action):
            return {"state": action}, 0, False, {}

    class Model:
        def infer(self, observation):
            return [1, 2]

    def evaluate(cfg, *, client, env_factory=lambda *a, **kw: Env()):
        env = env_factory(cfg, seed=7, episode_idx=0)
        env.step(client.infer(env.reset()))
        (cfg.output_dir / "training-label.json").write_text('{"positive": true}')
        (cfg.output_dir / "result.json").write_text("{}")
        return {
            "complete": True,
            "episodes": [{"episode_index": 0, "success": False, "episode_length": 1}],
        }

    root = tmp_path / "run"
    run_recorded_evaluation(evaluate, Config(root), client=Model())
    assert json.loads((root / "result.json").read_text())["task"]["success"] is False
    assert (root / "products/native/training-label.json").exists()
    assert not (root / "products/native/result.json").exists()
    assert any(r["category"] == "policy" for r in events(root))
    assert any(r["category"] == "benchmark" for r in events(root))


def test_nonterminal_benchmark_is_unscored_and_run_ids_do_not_collide(tmp_path):
    first = ExperimentRecorder(tmp_path / "a" / "agent")
    second = ExperimentRecorder(tmp_path / "b" / "agent")
    assert first.manifest["run_id"] != second.manifest["run_id"]
    episode = first.episode()
    episode.finish(
        "finish",
        verdict={"success": False, "status": "running", "steps": 5},
        source="benchmark.result",
    )
    first.finish("completed")
    result = json.loads((first.root / "result.json").read_text())
    assert result["task"]["success"] is None
    assert result["metrics"]["control_steps"] == 5
    assert events(first.root)[0]["run_id"] == first.manifest["run_id"]


def test_canonical_video_preserves_sparse_steps_without_execution_trace(tmp_path):
    import imageio_ffmpeg

    from robouse_rsi.runtime.launch.agent import save_environment_artifacts

    recording = ExperimentRecorder(tmp_path / "run")
    episode = recording.episode()
    for step in (0, 0, 10, 25, 25):
        observation = {
            "step": step,
            "images": {"overview": np.full((20, 24, 3), step, dtype=np.uint8)},
        }
        episode.call("benchmark", "observe", lambda: observation, role="environment")
    services = SimpleNamespace(bindings={"environment": SimpleNamespace(operations=("observe",))})
    save_environment_artifacts(None, services, {}, episode)
    # The shared recording finalizer owns media, regardless of method launcher.
    assert not (recording.root / "media").exists()
    episode.finish("completed")
    recording.finish("completed")
    recording.close()
    media = recording.root / "media" / episode.episode_id
    mapping = json.loads((media / "frames.json").read_text())
    assert [frame["control_step"] for frame in mapping["frames"]] == [0, 10, 25]
    assert mapping["timebase"] == "recorded_observations_not_wall_clock"
    reader = imageio_ffmpeg.read_frames(str(media / "trajectory.mp4"))
    assert next(reader)["size"] == (320, 256)
    assert len(list(reader)) == 3
    manifest = json.loads((recording.root / "manifest.json").read_text())
    assert manifest["media"][episode.episode_id]["source"] == "recorded_observations_not_wall_clock"
    assert manifest["recording"]["media_export"]["status"] == "exported"


def test_canonical_episode_score_is_exposed_without_overriding_explicit_score():
    from robouse_rsi.core.types import EpisodeResult
    from robouse_rsi.runtime.recording import task_result

    result = EpisodeResult(True, 68, "success", {"episode_score": 1.0})
    assert task_result(result, "benchmark.result")["score"] == 1.0
    assert (
        task_result({"success": False, "score": 0, "metrics": {"episode_score": 1}})["score"] == 0
    )
    assert task_result({"success": True})["score"] is None


def test_usage_counts_provider_calls_not_transport_copies(tmp_path):
    run = ExperimentRecorder(tmp_path / "run")
    episode = run.episode()
    for index in range(2):
        usage = {
            "input_tokens": 10,
            "output_tokens": 2,
            "input_tokens_details": {"cached_tokens": 3},
        }
        episode.event("llm", "usage.reported", operation_id=f"call-{index}", data={"usage": usage})
        episode.event(
            "llm", "response.received", operation_id=f"call-{index}", data={"usage": usage}
        )
        for event in ("codex_transport", "cache"):
            episode.event(
                "llm", event, operation_id=f"request-{index}", data={"record": {"usage": usage}}
            )
    # Missing operation IDs must not collapse unrelated provider responses.
    episode.event(
        "llm", "response.received", data={"usage": {"prompt_tokens": 4, "completion_tokens": 1}}
    )
    episode.event(
        "llm", "response.received", data={"usage": {"prompt_tokens": 4, "completion_tokens": 1}}
    )
    result = episode.finish("completed")
    aggregate = run.finish("completed")
    assert result["metrics"]["input_tokens"] == 28
    assert result["metrics"]["output_tokens"] == 6
    assert result["metrics"]["cached_input_tokens"] == 6
    assert result["metrics"]["usage_observations"] == 4
    assert aggregate["metrics"]["input_tokens"] == 28


def test_native_usage_is_latest_total_per_service_session(tmp_path):
    episode = ExperimentRecorder(tmp_path / "run").episode()
    for service in ("planner", "monitor"):
        for index, total in enumerate((10, 20, 20)):
            op = f"{service}-{index}"
            episode.event(
                "llm",
                "call.started",
                operation_id=op,
                data={
                    "operation": "next",
                    "service_id": service,
                    "session_id": "same-name",
                },
            )
            episode.event(
                "llm", "usage.reported", operation_id=op, data={"usage": {"input_tokens": 10}}
            )
            episode.event(
                "llm",
                "sdk.event",
                operation_id=op,
                data={
                    "session_id": "same-name",
                    "method": "thread/tokenUsage/updated",
                    "payload": {
                        "token_usage": {
                            "total": {"input_tokens": total, "output_tokens": total // 2}
                        }
                    },
                },
            )
    episode.event(
        "llm",
        "usage.reported",
        operation_id="independent-call",
        data={"usage": {"input_tokens": 5}},
    )
    metrics = episode.metrics()
    assert metrics["input_tokens"] == 45
    assert metrics["output_tokens"] == 20
    assert metrics["usage_observations"] == 3


@pytest.mark.parametrize("reason", ["failed", "interrupted", "running", "completed"])
@pytest.mark.parametrize("mode", ["standard", "replay"])
def test_diagnostic_logs_survive_unsuccessful_close(tmp_path, reason, mode):
    run = ExperimentRecorder(tmp_path / "run", mode=mode)
    episode = run.episode()
    work = episode.workspace
    secret = "sk-" + "a" * 40
    (work / "client.log").write_text(f"Traceback: simulator failed; {secret}")
    nested = work / "worker"
    nested.mkdir()
    (nested / "stderr.log").write_text("worker stopped")
    (work / "requests.jsonl").write_text("temporary payload")
    outside = tmp_path / "external.log"
    outside.write_text("must not follow symlinks")
    (work / "external.log").symlink_to(outside)
    episode.finish(reason)
    run.finish(reason)
    run.close()
    run.close()  # Closing twice must not duplicate diagnostics.
    assert not work.exists()
    logs = list((run.root / "diagnostics").rglob("*.log"))
    if reason == "completed":
        assert logs == []
    else:
        assert sorted(p.name for p in logs) == ["client.log", "stderr.log"]
        client = next(p for p in logs if p.name == "client.log").read_text()
        assert "Traceback: simulator failed" in client
        assert secret not in client and "[REDACTED]" in client
    assert not list((run.root / "diagnostics").rglob("*.jsonl"))


def test_failed_episode_logs_survive_even_when_overall_run_completed(tmp_path):
    run = ExperimentRecorder(tmp_path / "run")
    failed = run.episode("failed")
    (failed.workspace / "client.log").write_text("failure details")
    failed.finish("failed")
    completed = run.episode("completed")
    (completed.workspace / "client.log").write_text("normal output")
    completed.finish("completed")
    run.finish("completed")
    run.close()
    logs = list((run.root / "diagnostics").rglob("*.log"))
    assert len(logs) == 1 and logs[0].read_text() == "failure details"
