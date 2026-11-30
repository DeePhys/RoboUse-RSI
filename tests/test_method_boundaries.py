"""Method choices must change real inputs and actions without copying execution loops."""

import json
from copy import deepcopy
from dataclasses import replace
from types import SimpleNamespace

import pytest

from robouse_rsi.config.method import load_method, prepare_method
from robouse_rsi.methods.catalog import METHODS_ROOT, create
from robouse_rsi.orchestration.recovery.planning.window_review import PlanReviewStrategy


def write(path, value):
    path.write_text(json.dumps(value))
    return path


def test_component_documents_resolve_at_declaration_and_preserve_null_overrides(tmp_path):
    parent = tmp_path / "parent"
    parent.mkdir()
    write(parent / "tools.json", {"tools": ["move"], "obsolete": True, "nested": {"x": 1}})
    write(
        parent / "base.json",
        {
            "schema_version": 1,
            "components": {"execution": {"settings_files": ["tools.json"]}},
        },
    )
    write(tmp_path / "choices.json", {"obsolete": None, "nested": {"x": None, "y": 2}})
    child = write(
        tmp_path / "method.json",
        {
            "extends": "parent/base.json",
            "components": {
                "execution": {
                    "settings_files": ["choices.json"],
                    "settings": {"tools": ["look"]},
                }
            },
        },
    )
    values = load_method(child)["components"]["execution"]["settings"]
    assert values == {"tools": ["look"], "nested": {"y": 2}}
    write(tmp_path / "choices.json", {"nested": {"x": 3}})
    assert load_method(child)["components"]["execution"]["settings"]["nested"]["x"] == 3


class ImmediateRisk:
    def __init__(self, *, threshold, confirmations):
        self.threshold = threshold

    def update(self, verdict):
        return verdict["risk"] >= self.threshold


class CloseGripper(PlanReviewStrategy):
    def __init__(self, review, *, verification=False):
        def choose(request):
            result = deepcopy(review(request))
            if result["verdict"] == "repair":
                result["plan"] = [
                    {"op": "gripper", "arm": "left", "delta": [0, 0, 0], "gripper": "close"}
                ]
            return result

        super().__init__(choose, verification=verification)


def test_copied_method_criteria_and_recovery_change_real_supervision(tmp_path, monkeypatch):
    from test_window_supervision import make

    directory = create("supervision_choices", source="spotter", root=tmp_path)
    criterion = {"factory": f"{__name__}:ImmediateRisk"}
    recovery = {"factory": f"{__name__}:CloseGripper"}
    from robouse_rsi.config.documents import load_mapping

    settings = load_mapping(directory / "components.yaml")
    settings["components"]["intervention_rules"]["verification"]["supervision"].update(
        criteria=criterion, recovery=recovery
    )
    write(directory / "components.yaml", settings)
    config = prepare_method(directory / "settings.yaml").config
    loop, env, policy, judgments, repaired = make(
        tmp_path / "run",
        monkeypatch,
        criteria=config["supervision"]["criteria"],
        recovery=config["supervision"]["recovery"],
    )
    plans = []
    execute = loop.repair_api.execute_plan
    loop.repair_api.execute_plan = lambda plan: (plans.append(plan), execute(plan))[1]
    loop.run()
    assert repaired == [4]  # one screened window plus one bounded look-ahead
    assert plans[0][0]["arm"] == "left" and plans[0][0]["gripper"] == "close"
    assert judgments[1][0] == 7 and policy.resets == 2
    record = next(r for r in loop.memory.records() if r.provenance == "repair")
    assert record.proposed_action.actions[0].parameters["plan"] == plans[0]


class InvalidRecovery(PlanReviewStrategy):
    def intervene(self, request):
        from robouse_rsi.core.types import Action, ActionChunk

        decision = super().intervene(request)
        if decision.action is None:
            return decision
        return replace(
            decision,
            action=ActionChunk(
                (
                    Action(
                        "robot",
                        "repair_plan",
                        {
                            "plan": [
                                {
                                    "op": "nudge",
                                    "arm": "left",
                                    "delta": [10, 0, 0],
                                    "gripper": "hold",
                                }
                            ]
                        },
                    ),
                )
            ),
        )


def test_custom_recovery_cannot_bypass_execution_contract(tmp_path, monkeypatch):
    from test_window_supervision import make

    loop, env, policy, judgments, repaired = make(
        tmp_path, monkeypatch, recovery={"factory": f"{__name__}:InvalidRecovery"}
    )
    with pytest.raises(ValueError, match="motion bound"):
        loop.run()
    assert not repaired and loop.interventions == 0


def test_role_guidance_does_not_offer_repairs_during_verification():
    from robouse_rsi.config.context import ReviewPresentation, review_templates
    from robouse_rsi.orchestration.supervision.context import review_payload

    config = prepare_method(METHODS_ROOT / "spotter/settings.yaml").config
    templates = review_templates(config["supervision"]["prompt_files"])
    templates["repair"] = " CUSTOM REPAIR STRATEGY "
    settings = {
        "role": "judge",
        "risk_threshold": 7,
        "presentation": ReviewPresentation(templates=templates),
    }
    normal = review_payload({"metadata": {}, "images": []}, [], **settings)
    check = review_payload({"metadata": {}, "images": []}, [], verification=True, **settings)
    assert "CUSTOM REPAIR STRATEGY" in normal["prompt"]
    assert "CUSTOM REPAIR STRATEGY" not in check["prompt"]
    assert check["schema"]["properties"]["plan"]["maxItems"] == 0


def test_robot_api_selection_changes_prompt_and_rejects_unselected_call_before_motion():
    from robouse_rsi.config.robot_cells import RobotCellsConfig
    from robouse_rsi.execution.code.cells.episode import task_prompt
    from robouse_rsi.execution.code.cells.host import RobotHost
    from robouse_rsi.execution.code.kernel.host import CallFailed
    from robouse_rsi.execution.tools.robot_api import PUBLIC, select_api
    from robouse_rsi.execution.tools.robot_cells import Robot

    config = RobotCellsConfig(robot_api=["state"])
    prompt, _, _ = task_prompt(SimpleNamespace(_task=lambda: "inspect"), config)
    assert "### robot.state()" in prompt
    assert "### robot.goto(" not in prompt
    assert all(callable(getattr(RobotHost, "_" + name)) for name in PUBLIC)
    calls = []
    host = SimpleNamespace(
        over=lambda: False,
        robot_api=set(select_api(config.robot_api)),
        _goto=lambda *args, **kwargs: calls.append(args),
    )
    robot = Robot(lambda name, args, kwargs: RobotHost.dispatch(host, name, args, kwargs))
    with pytest.raises(CallFailed, match="no 'goto'"):
        robot.goto("left", [0, 0, 0])
    assert not calls
    with pytest.raises(ValueError, match="unregistered"):
        RobotCellsConfig(robot_api=["invented"])
