"""Basic ICL keeps full history; anchor sampling is an explicit independent choice."""

import json
from pathlib import Path
from unittest.mock import patch

import pytest

from robouse_rsi.cli.dispatch import run
from robouse_rsi.config.pipeline import PipelineConfig
from robouse_rsi.context.assembly.strategies import ICLContextStrategy
from robouse_rsi.context.assembly.types import ContextRequest
from robouse_rsi.context.memory.definition.unit import GapView, UnitView
from robouse_rsi.context.memory.episode import InteractionMemory
from robouse_rsi.context.memory.trajectory import TrajectoryMemory
from robouse_rsi.core.types import Action, ActionChunk, ExecutionReceipt, Interaction, Observation
from robouse_rsi.methods.robo_icl.memory import AnchoredInteractionMemory
from robouse_rsi.orchestration.assembly.pipeline import build_memory

ROOT = Path(__file__).resolve().parents[1]


def interaction(start, end):
    return Interaction(
        Observation("task", start),
        ActionChunk((Action("arm", "move"),) * 5),
        ExecutionReceipt(5, end - start, "observed", final_step=end),
        Observation("task", end),
    )


def test_full_history_is_default_and_has_no_gaps_or_capacity_limit():
    memory = InteractionMemory(maximum=200)
    for start in range(0, 200, 5):
        memory.append(interaction(start, start + 5))
    view = memory.context_view(Observation("task", 200))
    assert len([entry for entry in view.entries if isinstance(entry, UnitView)]) == 40
    assert not any(isinstance(entry, GapView) for entry in view.entries)
    assert len(memory.context()) == 40
    assert memory.live.stats["omitted_chunks"] == 0
    assert memory.capacity is None
    assert not TrajectoryMemory().anchors


def test_index_selection_drives_both_policy_inputs_and_preserves_archive():
    from robouse_rsi.context.selection.indices import IndexedTrajectoryView

    selector = IndexedTrajectoryView(keep=[0], retain_latest=False)
    memory = InteractionMemory(selection=selector)
    for step in range(3):
        memory.append(interaction(step, step + 1))
    observation = Observation("task", 3)

    with patch.object(selector, "build", wraps=selector.build) as build:
        interactions, items = memory.decision_history(observation)
        build.assert_called_once()
    assert [record.receipt.final_step for record in interactions] == [1]
    assert [item["receipt"].final_step for item in items if "receipt" in item] == [1]
    assert interactions == memory.context() and items == memory.context_items(observation)
    assert len(memory.records()) == 3


def test_identical_history_full_vs_anchor_changes_only_selection():
    full, anchored = InteractionMemory(200), AnchoredInteractionMemory(25, 200)
    for start in range(0, 55, 5):
        for memory in (full, anchored):
            memory.append(interaction(start, start + 5))
    current = Observation("task", 55)
    assert len(full.units()) == len(anchored.units()) == 11
    assert len(full.context()) == 11 and len(anchored.context()) == 8
    assert not any(isinstance(x, GapView) for x in full.context_view(current).entries)
    assert [
        (x.start, x.end) for x in anchored.context_view(current).entries if isinstance(x, GapView)
    ] == [(10, 15), (25, 30), (40, 45)]
    for memory in (full, anchored):
        context = ICLContextStrategy().build(
            ContextRequest(current, trajectory=memory.context_items(current))
        )
        assert context.strategy == "icl"


def test_full_history_keeps_zero_step_rejections_and_resets():
    memory = InteractionMemory()
    memory.append(interaction(0, 5))
    memory.append(interaction(5, 5))
    memory.append(interaction(5, 7))
    items = memory.context_items(Observation("task", 7))
    assert [x["receipt"].executed for x in items if "receipt" in x] == [5, 0, 2]
    assert len(memory.context()) == 3
    memory.reset()
    assert not memory.units()
    assert memory.context_items(Observation("task", 0)) == (
        {"observation": Observation("task", 0)},
    )


def test_full_history_rejects_missing_intervals_instead_of_fabricating_gaps():
    memory = TrajectoryMemory()
    memory.capture(5, 10, [])
    with pytest.raises(ValueError, match="missing history"):
        memory.context_view(10)


def test_defaults_and_invalid_sampling_options(tmp_path):
    path = tmp_path / "config.json"
    data = {"benchmark": {"name": "robodojo"}, "agent": {"policy_family": "icl"}}
    path.write_text(json.dumps(data))
    config = PipelineConfig.load(path)
    assert config.context["strategy"] == "icl"
    assert config.memory == {"strategy": "full"}
    assert type(build_memory(config)) is InteractionMemory
    data["memory"] = {"strategy": "full", "capacity": 25}
    path.write_text(json.dumps(data))
    with pytest.raises(ValueError, match="omit memory.capacity"):
        PipelineConfig.load(path)


def test_icl_routes_full_and_reproduction_profile_routes_anchored():
    with patch("robouse_rsi.cli.commands.run.icl", return_value=0) as dispatch:
        assert run("run", ["icl", "align_blocks", "--shots", "0", "--dry-run"]) == 0
        assert dispatch.call_args.args[0][-2:] == ["--memory-strategy", "full"]
        assert (
            run(
                "run",
                ["icl", "align_blocks", "--shots", "0", "--memory-strategy=anchored", "--dry-run"],
            )
            == 0
        )
        assert "--memory-strategy=anchored" in dispatch.call_args.args[0]
        assert "full" not in dispatch.call_args.args[0]
        assert (
            run(
                "run",
                ["--config", str(ROOT / "robouse_rsi/config/profiles/icl_only.json"), "--dry-run"],
            )
            == 0
        )
        args = dispatch.call_args.args[0]
        assert args[args.index("--memory-strategy") + 1] == "full"
        assert (
            run(
                "run",
                [
                    "--config",
                    str(ROOT / "robouse_rsi/config/profiles/icl_zero_shot.json"),
                    "--dry-run",
                ],
            )
            == 0
        )
        args = dispatch.call_args.args[0]
        assert args[args.index("--memory-strategy") + 1] == "anchored"


def test_owned_agent_selects_memory_without_monkeypatch(tmp_path, monkeypatch):
    from robouse_rsi.methods.robo_icl.memory import AnchoredTrajectoryMemory
    from robouse_rsi.methods.robo_icl.policy import ICLAgent

    config = tmp_path / "harness.json"
    config.write_text(
        json.dumps({"live_anchor_count": 25, "feedback_frames": 1, "live_retain_latest": True})
    )
    monkeypatch.setenv("ASTRA_HARNESS_CONFIG", str(config))
    monkeypatch.setenv("ASTRA_LOG_DIR", str(tmp_path / "logs"))
    for strategy, cls, omissions in [
        ("full", TrajectoryMemory, 0),
        ("anchored", AnchoredTrajectoryMemory, 3),
    ]:
        agent = ICLAgent({"provider": "codex", "memory_strategy": strategy})
        assert type(agent.live_memory) is cls
        agent.live_memory.configure(200)
        for start in range(0, 55, 5):
            agent.live_memory.capture(start, start + 5, [])
        assert agent.live_memory.stats["omitted_chunks"] == omissions
        agent.close()
