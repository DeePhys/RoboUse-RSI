"""Workflow selection validates before starting external services."""

from types import SimpleNamespace

import pytest
from external_assets import asset_file

from robouse_rsi.orchestration.registry import builtin_methods


def test_selected_entrypoint_only_and_incompatible_context_rejected(monkeypatch):
    calls = []

    class Custom:
        context_kind = "agent"

        def __init__(self, label):
            self.label = label

        def run(self, context):
            return context.finish(self.label)

    def select(**query):
        calls.append(query)
        return [SimpleNamespace(load=lambda: Custom)]

    monkeypatch.setattr("robouse_rsi.orchestration.registry.entry_points", select)
    method = builtin_methods().build(
        {"name": "custom", "settings": {"label": "done"}}, context_kind="agent"
    )
    assert method.label == "done"
    assert calls == [{"group": "robouse_rsi.methods", "name": "custom"}]
    with pytest.raises(ValueError, match="different runtime"):
        builtin_methods().build({"name": "agent"}, context_kind="window_supervision")


@pytest.mark.parametrize(
    "spec",
    [
        {"name": "window_supervision", "settings": {"screen_every": 0}},
        {"name": "window_supervision", "settings": {"screening": "false"}},
        {"name": "window_supervision", "settings": {"verify_repairs": 1}},
        {"name": "window_supervision", "unknown": True},
    ],
)
def test_invalid_workflow_settings(spec):
    with pytest.raises(ValueError):
        builtin_methods().build(spec, context_kind="window_supervision")


def test_method_validation_happens_before_service_construction(tmp_path, monkeypatch):
    import json

    from robouse_rsi.orchestration.assembly.agent import run_from_options

    path = asset_file("robouse_rsi/config/agent.example.json")
    config = json.loads(path.read_text())
    config["method"] = {"name": "window_supervision"}
    source = tmp_path / "agent.json"
    source.write_text(json.dumps(config))

    def forbidden(*args, **kwargs):
        raise AssertionError("Service constructed before method validation")

    monkeypatch.setattr("robouse_rsi.orchestration.assembly.agent.ServiceRuntime", forbidden)
    with pytest.raises(ValueError, match="different runtime"):
        run_from_options(SimpleNamespace(config=source, dry_run=True))


def test_escalation_gate_resets_on_low_risk_and_validates_detector_contract():
    from robouse_rsi.orchestration.rules import ConsecutiveRisk

    gate = ConsecutiveRisk(threshold=7, confirmations=2)
    assert not gate.update({"risk": 8, "reason": "missed"})
    assert not gate.update({"risk": 2, "reason": "progress"})
    assert not gate.update({"risk": 9, "reason": "missed"})
    assert gate.update({"risk": 7, "reason": "still missed"})
    assert gate.streak == 0
    for value in (True, 7.5, float("nan"), -1, 11):
        with pytest.raises(ValueError, match="integers"):
            gate.update({"risk": value, "reason": "invalid"})
