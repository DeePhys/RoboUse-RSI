"""Full-history controls retain public feedback while excluding simulator state."""

import hashlib
import json

import numpy as np
import pytest

from robouse_rsi.core.types import Observation
from robouse_rsi.evaluation.records.embodied_evo_history import export_public_history
from robouse_rsi.runtime.recording import ExperimentRecorder


def test_public_history_keeps_program_images_feedback_and_checks_versions(tmp_path):
    root = tmp_path / "run"
    recorder = ExperimentRecorder(
        root, {"task": "fixture", "code_session": {"phase": "playground"}}
    )
    episode = recorder.episode()
    program = "marker = 1\nraise ValueError('after action')"
    image = np.zeros((4, 4, 3), dtype=np.uint8)
    observation = Observation(
        "fixture",
        1,
        {"overview": image},
        {"joint": [1.0]},
        metadata={"object_truth": "must-not-export", "calibration": [42]},
    )
    episode.event(
        "runtime",
        "memory.appended",
        data={
            "interaction": {
                "call": {"name": "python.execute", "arguments": {"code": program}},
                "before": observation,
                "after": observation,
            }
        },
    )
    directory = episode.directory / "programs"
    directory.mkdir()
    (directory / "code-0001.py").write_text(program)
    (directory / "code-0001.json").write_text(
        json.dumps(
            {
                "ok": False,
                "stdout": "marker=1",
                "stderr": "ValueError: after action",
                "budget": {"executions_used": 1},
                "private_simulator_state": "must-not-export",
            }
        )
    )
    recorder.close()
    (root / "result.json").write_text(json.dumps({"execution": {"status": "finished"}}))
    destination = tmp_path / "history.json"
    receipt = export_public_history(root, destination)
    data = destination.read_bytes()
    assert receipt["sha256"] == hashlib.sha256(data).hexdigest()
    context = json.loads(data)
    entry = context["submissions"][0]
    assert entry["program"] == program
    assert entry["feedback"]["stderr"] == "ValueError: after action"
    assert entry["observation_after"]["images"]["overview"].startswith("data:image/")
    assert "object_truth" not in data.decode() and "calibration" not in data.decode()
    assert "private_simulator_state" not in data.decode()
    (directory / "code-0001.py").write_text("tampered")
    with pytest.raises(ValueError, match="differ"):
        export_public_history(root, destination)


def test_test_context_checks_hash_before_starting_kernel(tmp_path):
    from test_native_methods import Robot

    from robouse_rsi.context.knowledge.workspace import WorkspaceKnowledge
    from robouse_rsi.execution.code.session import PersistentCodeSession

    source = WorkspaceKnowledge(
        tmp_path / "knowledge", access="write", frozen_root=tmp_path / "frozen"
    )
    source.freeze()
    path = tmp_path / "history.json"
    path.write_text(json.dumps({"protocol": "embodied-evo-public-history-v1", "submissions": []}))
    options = {
        "knowledge_access": "read",
        "knowledge_root": tmp_path / "fresh",
        "frozen_root": tmp_path / "frozen",
        "context_file": path,
    }
    with pytest.raises(ValueError, match="checksum"):
        PersistentCodeSession(Robot(), tmp_path / "session", **options, context_sha256="0" * 64)
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    session = PersistentCodeSession(Robot(), tmp_path / "session", **options, context_sha256=digest)
    try:
        assert session.history_context["submissions"] == []
        assert not session.allow_reset and session.knowledge.files() == {}
        from types import SimpleNamespace

        from robouse_rsi.core.decisions import DecisionInput
        from robouse_rsi.execution.code.session import SessionAgent

        requests = []
        agent = SessionAgent(
            SimpleNamespace(decide=lambda request, **kw: requests.append(request)), session
        )
        agent.decide(DecisionInput(Observation("fresh Test", 0)))
        assert requests[0].trigger["frozen_knowledge"]["files"] == {}
        assert requests[0].trigger["frozen_knowledge"]["sha256"] == source.digest({})
    finally:
        session.close()
