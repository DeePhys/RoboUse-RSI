"""State transitions and failure accounting for native policy supervision."""

import threading
from dataclasses import replace
from types import SimpleNamespace

import pytest

from robouse_rsi.core.types import Observation
from robouse_rsi.orchestration.recovery.planning.window_review import validate_judgment
from robouse_rsi.runtime.runners.window_supervision import WindowSupervisor


class Environment:
    def __init__(self, limit=14):
        self.step = 0
        self.limit = limit
        self.owner = threading.get_ident()

    def is_episode_end(self):
        assert threading.get_ident() == self.owner
        return self.step >= self.limit

    def take_action(self, action):
        assert threading.get_ident() == self.owner
        self.step += 1

    def get_obs(self):
        assert threading.get_ident() == self.owner
        return {"step": self.step}

    def observe(self):
        assert threading.get_ident() == self.owner
        return Observation("align blocks", self.step, {}, {})

    def begin_repair(self):
        pass

    def stop(self):
        self.limit = self.step

    def result(self):
        return {"steps": self.step, "success": False, "terminal": self.step >= self.limit}


class Policy:
    def __init__(self):
        self.resets = 0

    def call(self, func_name, **kwargs):
        if func_name == "reset":
            self.resets += 1
        if func_name == "get_action":
            return [{"joints": [0]}]


def make(tmp_path, monkeypatch, *, screen_error=False, repair_steps=1, **extensions):
    env, policy = Environment(), Policy()
    import robouse_rsi.runtime.runners.window_supervision as module

    monkeypatch.setattr(
        module,
        "save_observation",
        lambda obs, root: (replace(obs, images={"montage": f"{obs.step}.jpg"}), {"step": obs.step}),
    )
    screens = []
    judgments = []
    repair_at = []

    def screen(payload, **kwargs):
        screens.append(payload)
        if screen_error:
            raise RuntimeError("transport failed")
        return {"risk": 8, "reason": "repeated missed grasp"}

    def judge(payload, **kwargs):
        judgments.append((env.step, payload))
        if len(judgments) == 1:
            return {
                "verdict": "repair",
                "reason": "open and retry",
                "plan": [{"op": "gripper", "arm": "right", "delta": [0, 0, 0], "gripper": "open"}],
            }
        return {"verdict": "continue", "reason": "progress resumed", "plan": []}

    def repair(plan):
        repair_at.append(env.step)
        for _ in range(repair_steps):
            env.take_action({})
        return {"ok": repair_steps > 0, "steps": repair_steps}

    loop = WindowSupervisor(
        environment=env,
        policy=policy,
        bridge=env,
        screen=SimpleNamespace(call=screen),
        judge=SimpleNamespace(call=judge),
        repair_api=SimpleNamespace(execute_plan=repair),
        directory=tmp_path,
        window_chunks=2,
        **extensions,
    )
    return loop, env, policy, judgments, repair_at


def test_confirm_fresh_judge_repair_handback_verify(tmp_path, monkeypatch):
    loop, env, policy, judgments, repaired = make(tmp_path, monkeypatch)
    report = loop.run()
    assert repaired == [6]  # two confirmed windows + exactly one look-ahead
    assert judgments[0][0] == 6  # current state, not the screened step 4
    assert judgments[1][0] == 9  # repair step + next policy window
    assert "POST-REPAIR" in judgments[1][1]["prompt"]
    assert policy.resets == 2
    assert report["interventions"] == 1
    assert [x.provenance for x in loop.memory.records()].count("repair") == 1
    from robouse_rsi.evaluation.records.experiments import events

    saved = events(tmp_path, category="runtime", resolve=True)
    assert any(r["event"] == "memory.finalized" for r in saved)
    assert not (tmp_path / "memory.json").exists()


def test_review_error_stops_after_bounded_lookahead(tmp_path, monkeypatch):
    loop, env, policy, judgments, repaired = make(tmp_path, monkeypatch, screen_error=True)
    with pytest.raises(RuntimeError, match="transport failed"):
        loop.run()
    assert env.step == 4
    assert not judgments and not repaired
    assert env._policy_failure["classification"] == "supervision_service_failure"
    assert "infrastructure_error" in (tmp_path / "result.json").read_text()


def test_failed_ik_zero_step_repair_still_hands_back(tmp_path, monkeypatch):
    loop, env, policy, judgments, repaired = make(tmp_path, monkeypatch, repair_steps=0)
    loop.run()
    assert policy.resets == 2
    assert judgments[1][0] == 8


@pytest.mark.parametrize(
    "value",
    [
        {
            "verdict": "continue",
            "reason": "",
            "plan": [{"op": "gripper", "arm": "right", "delta": [0, 0, 0], "gripper": "open"}],
        },
        {"verdict": "repair", "reason": "", "plan": []},
        {
            "verdict": "repair",
            "reason": "",
            "plan": [{"op": "nudge", "arm": "right", "delta": [0, 0, 0.3], "gripper": "hold"}],
        },
    ],
)
def test_repair_contract_rejects_invalid_decisions(value):
    with pytest.raises(ValueError):
        validate_judgment(value)


def test_business_arguments_do_not_reach_kit_and_restore_on_error(monkeypatch):
    import sys

    from robouse_rsi.runtime.hosts.kit_args import isolated_kit_arguments

    args = ["robouse_rsi", "--task", "align_blocks", "--kit_args", "--enable camera", "--info"]
    monkeypatch.setattr(sys, "argv", args[:])
    with pytest.raises(RuntimeError):
        with isolated_kit_arguments():
            assert sys.argv == ["robouse_rsi", "--info"]
            sys.argv.append("--/app/hangDetector/enabled=false")
            raise RuntimeError("startup")
    assert sys.argv == args


def test_native_supervision_default_is_one_policy_chunk():
    from robouse_rsi.cli.commands.run import build_robodojo_parser as build_parser

    parser = build_parser()
    assert parser.get_default("window_chunks") == 1


def test_workflow_can_disable_supervision_without_changing_executor(tmp_path, monkeypatch):
    from robouse_rsi.orchestration.registry import builtin_workflows

    loop, env, policy, judgments, repaired = make(tmp_path, monkeypatch, screen_error=True)
    loop.workflow = builtin_workflows().build(
        {"name": "window_supervision", "settings": {"screening": False}},
        context_kind="window_supervision",
    )
    report = loop.run()
    assert report["steps"] == 14 and report["windows"] == 7
    assert report["review_calls"] == report["interventions"] == 0
    assert not judgments and not repaired and policy.resets == 1


def test_no_screener_still_judges_every_window_and_verifies_repairs(tmp_path, monkeypatch):
    from robouse_rsi.orchestration.workflows.window_supervision import WindowSupervisionWorkflow

    loop, env, policy, judgments, repaired = make(tmp_path, monkeypatch, screen_error=True)
    loop.workflow = WindowSupervisionWorkflow(screening=False, judge_without_screen=True)
    report = loop.run()
    assert repaired == [2]
    assert len(judgments) == report["windows"] == report["review_calls"]
    assert "POST-REPAIR" in judgments[1][1]["prompt"]
    assert report["interventions"] == 1 and policy.resets == 2
    from robouse_rsi.core.recording.format import LAYOUT
    from robouse_rsi.evaluation.records.interaction_records import read_episode_events

    assert not any(
        row["event"] == "screen"
        for row in read_episode_events(
            tmp_path / "episodes/episode_000", category="runtime", storage=LAYOUT
        )
    )


def test_short_and_full_use_canonical_judge_history_and_keep_first_images(tmp_path, monkeypatch):
    from robouse_rsi.config.context import ReviewHistory
    from robouse_rsi.orchestration.workflows.window_supervision import WindowSupervisionWorkflow

    loop, env, policy, judgments, repaired = make(tmp_path, monkeypatch, screen_error=True)
    loop.workflow = WindowSupervisionWorkflow(screening=False, judge_without_screen=True)
    loop.history_config = ReviewHistory(telemetry_chunks=3, keep_recent_turns=3)
    loop.run()
    from robouse_rsi.context.selection.reviews import review_history

    records = loop.memory.records()
    short_tel, short = review_history(records, telemetry_chunks=3, keep_recent_turns=3)
    full_tel, full = review_history(records, telemetry_chunks=10, keep_recent_turns=20)
    assert len(short_tel) == 3 and len(full_tel) > 3
    assert len(short) == len(full) == len(judgments)
    assert short[0]["images"] and all(turn["images"] for turn in short[-3:])
    assert all(not turn["images"] and turn["abbreviated"] for turn in short[1:-3])
    assert all(turn["images"] and not turn["abbreviated"] for turn in full)
    assert len(judgments[0][1]["images"]) == 2
    assert len(judgments[-1][1]["images"]) == 10  # first + last 3 + current
    assert loop.memory.records() == records
    assert all(i.receipt.executed == 0 for i in records if i.provenance == "judge")


def test_one_shot_attaches_images_only_to_judge_and_records_identity(tmp_path, monkeypatch):
    loop, env, policy, judgments, repaired = make(tmp_path, monkeypatch)
    loop.examples = {
        "prompt": "WORKED EXAMPLES (1). Example picture is attachment 1.",
        "images": ["example.jpg"],
        "example_ids": ["training/align_blocks/demo1"],
        "examples": [{"id": "training/align_blocks/demo1", "family": "robodojo"}],
    }
    _, screen_payload, _ = loop.review("screen", {"metadata": {}, "images": ["live.jpg"]})
    assert screen_payload["images"] == ["live.jpg"]
    report = loop.run()
    assert all(payload["images"][0] == "example.jpg" for _, payload in judgments)
    assert all("WORKED EXAMPLES (1)" in payload["prompt"] for _, payload in judgments)
    assert report["supervision"]["examples"] == loop.examples["examples"]


def test_no_screener_mode_rejects_contradictory_switches():
    from robouse_rsi.orchestration.workflows.window_supervision import WindowSupervisionWorkflow

    with pytest.raises(ValueError, match="requires screening=false"):
        WindowSupervisionWorkflow(judge_without_screen=True)


def test_workflow_screen_frequency_and_verification_are_independent(tmp_path, monkeypatch):
    from robouse_rsi.orchestration.workflows.window_supervision import WindowSupervisionWorkflow

    loop, env, policy, judgments, repaired = make(tmp_path, monkeypatch)
    loop.workflow = WindowSupervisionWorkflow(screen_every=2, verify_repairs=False)
    loop.run()
    assert repaired == [10]  # screens at steps 4 and 8; fresh review at step 10
    assert all("POST-REPAIR" not in payload["prompt"] for _, payload in judgments)
    assert policy.resets == 2


def test_custom_escalation_policy_reuses_supervision_runtime(tmp_path, monkeypatch):
    from robouse_rsi.orchestration.rules import ConsecutiveRisk
    from robouse_rsi.orchestration.workflows.window_supervision import WindowSupervisionWorkflow

    class ImmediateReview(WindowSupervisionWorkflow):
        def make_gate(self, context):
            return ConsecutiveRisk(threshold=7, confirmations=1)

    loop, env, policy, judgments, repaired = make(tmp_path, monkeypatch)
    loop.workflow = ImmediateReview()
    loop.run()
    assert repaired == [4]  # one high-risk window + one bounded look-ahead
    assert "POST-REPAIR" in judgments[1][1]["prompt"]


def test_custom_workflow_cannot_queue_unbounded_screens(tmp_path, monkeypatch):
    class InvalidFlow:
        context_kind = "window_supervision"

        def run(self, context):
            snapshot = context.window()
            context.start_screen(snapshot, asynchronous=True)
            context.start_screen(snapshot, asynchronous=True)

    loop, env, policy, judgments, repaired = make(tmp_path, monkeypatch)
    loop.workflow = InvalidFlow()
    with pytest.raises(RuntimeError, match="one screen"):
        loop.run()
    assert env.step == 2 and not judgments and not repaired
    assert env._policy_failure["official_score"] is None
