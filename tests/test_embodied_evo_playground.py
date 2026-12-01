"""Reset replenishes native actions, never submissions or exploration time."""

from pathlib import Path
from types import SimpleNamespace

import pytest
from test_native_methods import Robot, context

from robouse_rsi.execution.code.session import PersistentCodeSession
from robouse_rsi.integrations.benchmarks.codecs.robodojo_playground import RoboDojoPlaygroundCodec


def test_native_workspaces_and_exchange_do_not_follow_simulator_cwd(tmp_path):
    from robouse_rsi.config.agent_paths import resolve_agent_paths

    config = {
        "services": {
            "model": {"adapter": "file_relay", "settings": {"directory": "../runs/exchange"}}
        },
        "code_session": {
            "knowledge_root": "../runs/working",
            "frozen_root": "../runs/frozen",
            "context_file": "../runs/history.json",
        },
        "recording": {"dataset_root": "../datasets"},
    }
    repository = tmp_path / "repository"
    resolved = resolve_agent_paths(config, repository)
    assert Path(resolved["code_session"]["knowledge_root"]).resolve() == tmp_path / "runs/working"
    assert Path(resolved["code_session"]["frozen_root"]).resolve() == tmp_path / "runs/frozen"
    assert (
        Path(resolved["services"]["model"]["settings"]["directory"]).resolve()
        == tmp_path / "runs/exchange"
    )
    assert config["code_session"]["knowledge_root"] == "../runs/working"


def test_knowledge_overwrites_preserve_executable_versions(tmp_path):
    import json

    from robouse_rsi.context.knowledge.workspace import WorkspaceKnowledge

    store = WorkspaceKnowledge(
        tmp_path / "knowledge", access="write", frozen_root=tmp_path / "frozen"
    )
    first = store.write("skills/partial.py", "def partial(): return 1\n")
    second = store.write("skills/partial.py", "def partial(): return 2\n")
    assert first["sha256"] != second["sha256"]
    versions = store.root / ".versions"
    assert (
        json.loads((versions / second["version"]).read_text())["previous"]
        == "def partial(): return 1\n"
    )
    store.write(
        "lessons/partial.md",
        "Observed local step only. Whole task failed; contact hypothesis unverified.",
    )
    store.freeze()
    frozen = WorkspaceKnowledge(tmp_path / "test", access="read", frozen_root=tmp_path / "frozen")
    namespace = {}
    exec(frozen.files()["skills/partial.py"], namespace)
    assert namespace["partial"]() == 2
    assert len(list(versions.glob("*.json"))) == 3


def test_reward_snapshot_clones_mutable_data_but_retains_native_handles():
    import numpy as np

    from robouse_rsi.integrations.benchmarks.state.robodojo import RoboDojoStateMixin

    class NativeHandle:
        def __deepcopy__(self, memo):
            raise RuntimeError("USD stage cannot be pickled")

    handle = NativeHandle()
    original = {"predicate": {"stage": handle, "score": np.array([0.0])}, "completed": [False]}
    copied = RoboDojoStateMixin()._clone_reward_state(original)
    assert copied["predicate"]["stage"] is handle
    original["predicate"]["score"][0] = 1
    original["completed"][0] = True
    assert copied["predicate"]["score"][0] == 0 and copied["completed"] == [False]


def test_reset_preserves_namespace_and_cumulative_budgets(tmp_path):
    robot = Robot()
    clock = [0.0]
    resets = []
    session = PersistentCodeSession(
        robot,
        tmp_path / "programs",
        knowledge_access="write",
        allow_reset=True,
        reset_scene=lambda: resets.append(robot.step),
        clock=lambda: clock[0],
        knowledge_root=str(tmp_path / "knowledge"),
        frozen_root=str(tmp_path / "frozen"),
        max_executions=2,
        max_steps=1,
        wall_timeout=5,
    )
    try:
        first = session.execute({"code": "marker=19\nstep({'value':[0]})"}, context(robot))
        assert first.executed_steps == 1
        clock[0] = 2
        second = session.execute(
            {"code": "reset()\nassert marker==19\nstep({'value':[0]})"}, context(robot)
        )
        assert second.status == "completed" and second.executed_steps == 1
        assert resets == [1]
        budget = session.budget()
        assert budget["executions_used"] == 2 and budget["executions_remaining"] == 0
        assert budget["native_steps_used"] == 1 and budget["total_executed_steps"] == 2
        assert budget["resets"] == 1 and budget["seconds_remaining"] == 3
        with pytest.raises(RuntimeError, match="execution budget"):
            session.execute({"code": "reset()"}, context(robot))
        assert resets == [1]
        assert (tmp_path / "programs/workspace/solution.py").read_text().startswith("reset()")
        assert len(list((tmp_path / "programs").glob("code-*.py"))) == 2
    finally:
        session.close()


def test_wall_limit_survives_reset_and_closes_worker(tmp_path):
    clock = [0.0]
    session = PersistentCodeSession(
        Robot(),
        tmp_path / "programs",
        knowledge_access="write",
        allow_reset=True,
        reset_scene=lambda: None,
        clock=lambda: clock[0],
        wall_timeout=2,
        knowledge_root=str(tmp_path / "knowledge"),
        frozen_root=str(tmp_path / "frozen"),
    )
    session.execute({"code": "reset()"}, context(session.robot))
    clock[0] = 3
    with pytest.raises(RuntimeError, match="wall budget"):
        session.execute({"code": "reset()"}, context(session.robot))
    assert session.resets == 1 and session.kernel.proc is None


def test_test_phase_cannot_invoke_supplied_reset(tmp_path):
    from robouse_rsi.context.knowledge.workspace import WorkspaceKnowledge

    WorkspaceKnowledge(
        tmp_path / "knowledge", access="write", frozen_root=tmp_path / "frozen"
    ).freeze()
    called = []
    session = PersistentCodeSession(
        Robot(),
        tmp_path / "programs",
        knowledge_access="read",
        allow_reset=False,
        reset_scene=lambda: called.append(True),
        knowledge_root=str(tmp_path / "knowledge"),
        frozen_root=str(tmp_path / "frozen"),
    )
    try:
        result = session.execute({"code": "reset()"}, context(session.robot))
        assert "forbidden" in result.data["stderr"] and not called
    finally:
        session.close()


def test_native_reset_keeps_control_indices_and_splits_datasets(tmp_path):
    from robouse_rsi.runtime.datasets.robot import split_segments

    codec = RoboDojoPlaygroundCodec()
    native = SimpleNamespace(
        take_action_cnt=[1],
        step_lim=2,
        get_obs=lambda: {"instruction": "fixture"},
        reset=lambda **kwargs: native.take_action_cnt.__setitem__(0, 0),
    )
    first = codec.observe(native)
    codec.initial = SimpleNamespace(snapshot={}, _apply_snapshot=lambda _: native.reset())
    before = codec.action_schema(native)
    codec.reset(native, seed=[7])
    assert codec.observe(native).step == first.step == 1
    assert codec.observe(native).metadata["native_step"] == 0
    assert not codec.episode_done(native)
    after = codec.action_schema(native)
    assert before["scene_segment"] == 0 and after["scene_segment"] == 1
    # One control before and one after reset cannot become a continuous episode.
    frames = [
        {"action": {"value": [0]}, "action_schema": before, "control_step": 0, "fps": 25},
        {"action": {"value": [0]}, "action_schema": after, "control_step": 1, "fps": 25},
    ]
    assert len(split_segments(tmp_path, frames)) == 2
