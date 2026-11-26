"""Capability projection distinguishes declarations, overrides and recorded evidence."""

import json
import threading
from http.client import HTTPConnection

import pytest

from openrsi.core.recording import SCHEMA_VERSION
from openrsi.core.recording_format import LAYOUT, pack_interaction
from openrsi.ui import capabilities as projection
from openrsi.ui.server import VERSIONED_STATIC, DashboardServer


def run(tmp_path, method="direct", config=None, episodes=None):
    root = tmp_path / "run"
    root.mkdir()
    manifest = {
        "schema_version": SCHEMA_VERSION,
        "run_id": "test-run",
        "name": "spotter-looking-name",
        "run_label": "test-run",
        "experiment": {"name": "spotter-looking-name", "method": method},
        "episodes": episodes or [],
        "recording": {},
    }
    (root / "manifest.json").write_text(json.dumps(manifest))
    if config is not None:
        (root / "config.json").write_text(json.dumps(config))
    return root, manifest


def role(view, identifier):
    return next(item for item in view["roles"] if item["id"] == identifier)


def feature(view, identifier):
    return next(
        item for group in view["roles"] for item in group["features"] if item["id"] == identifier
    )


def event(identifier="event-1", event="plan.updated", category="runtime", episode="a", **data):
    return {
        "schema_version": SCHEMA_VERSION,
        "event_id": identifier,
        "event": event,
        "category": category,
        "episode_id": episode,
        "sequence": 1,
        "timestamp": "2026-11-20T00:00:00Z",
        "data": data,
    }


@pytest.mark.parametrize(
    ("method", "learning", "verification", "python"),
    [
        ("RoboProbe", "disabled", "disabled", "disabled"),
        ("RoboICL", "disabled", "disabled", "disabled"),
        ("PyRUA-Lean", "disabled", "disabled", "enabled"),
        ("HexaShell", "disabled", "disabled", "enabled"),
        ("HarnessVLA", "disabled", "disabled", "disabled"),
        ("EMERGE-Policy", "disabled", "enabled", "disabled"),
        ("Spotter", "disabled", "enabled", "disabled"),
        ("EmbodiedEVO", "enabled", "disabled", "enabled"),
    ],
)
def test_installed_method_presets_have_explicit_provenance(
    tmp_path, method, learning, verification, python
):
    root, manifest = run(tmp_path, method)
    view = projection.capabilities(root, manifest)
    assert view["source"]["kind"] == "method_preset"
    assert "not effective runtime" in view["source"]["label"]
    assert role(view, "learning")["state"] == learning
    assert feature(view, "detection_verification")["state"] == verification
    assert feature(view, "persistent_python")["state"] == python
    assert len(view["roles"]) == 5 and all(len(item["features"]) == 4 for item in view["roles"])
    assert not view["errors"]


def test_unknown_legacy_method_is_not_inferred_from_run_name(tmp_path):
    root, manifest = run(tmp_path)
    view = projection.capabilities(root, manifest)
    assert view["method"]["id"] == "direct"
    assert view["source"]["kind"] == "unknown"
    assert all(item["state"] == "unknown" for item in view["roles"])
    assert all(not item["implementations"] for item in view["roles"])


def test_legacy_roboicl_context_records_establish_context_evidence(tmp_path):
    root, manifest = run(tmp_path, episodes=["a"])
    directory = root / "episodes" / "a"
    directory.mkdir(parents=True)
    names = ["context_window", "image_budget", "head_calibration_context", "train_reference_checks"]
    rows = [event(identifier=name, event=name, record={"saved": True}) for name in names]
    (directory / "runtime.jsonl").write_text("".join(json.dumps(row) + "\n" for row in rows))
    view = projection.capabilities(root, manifest)
    assert role(view, "context")["state"] == "enabled"
    assert feature(view, "input_assembly")["evidence_count"] == 3
    assert feature(view, "history_demonstrations")["evidence_count"] == 2
    assert feature(view, "selection_retrieval")["evidence_count"] == 1
    assert {row["event_id"] for row in feature(view, "input_assembly")["evidence"]} == set(
        names[:3]
    )
    assert role(view, "learning")["state"] == "unknown"


def test_recorded_composition_replaces_named_method_preset(tmp_path):
    root, manifest = run(
        tmp_path,
        "Spotter",
        {
            "roles": {"orchestration": "loop"},
            "components": {
                "loop": {
                    "implementation": "code",
                    "protocol": "direct",
                    "workflow": {"name": "sequential"},
                }
            },
        },
    )
    view = projection.capabilities(root, manifest)
    assert view["source"]["kind"] == "recorded_config"
    assert role(view, "orchestration")["implementations"] == ["Code"]
    assert feature(view, "agents_workflows")["state"] == "enabled"
    assert feature(view, "detection_verification")["state"] == "disabled"


def test_readonly_test_disables_learning_without_hiding_knowledge(tmp_path):
    root, manifest = run(
        tmp_path,
        "EmbodiedEVO",
        {
            "code_session": {"phase": "test"},
            "knowledge": {"access": "read"},
        },
    )
    view = projection.capabilities(root, manifest)
    assert role(view, "learning")["state"] == "disabled"
    assert "Read-only" in feature(view, "skill_lesson_drafts")["summary"]
    assert feature(view, "knowledge_versions")["state"] == "enabled"
    assert feature(view, "persistent_python")["state"] == "enabled"


def test_historic_learning_does_not_enable_readonly_publication(tmp_path):
    root, manifest = run(
        tmp_path,
        "EmbodiedEVO",
        {
            "code_session": {"phase": "test"},
            "knowledge": {"access": "read"},
        },
        ["a"],
    )
    directory = root / "episodes" / "a"
    directory.mkdir(parents=True)
    (directory / "runtime.jsonl").write_text(json.dumps(event(event="knowledge.written")) + "\n")
    view = projection.capabilities(root, manifest)
    assert role(view, "learning")["state"] == "disabled"
    assert feature(view, "skill_lesson_drafts")["evidence_count"] == 1


@pytest.mark.parametrize(
    "config",
    [
        {"code_session": None, "verification": False},
        {"components": {"workflow": {"name": "sequential"}}},
        {"method": {"name": "sequential"}, "verification": False},
        {"roles": {"orchestration": "missing"}, "components": {}},
    ],
)
def test_native_overrides_never_resurrect_named_method_preset(tmp_path, config):
    root, manifest = run(tmp_path, "Spotter", config)
    view = projection.capabilities(root, manifest)
    assert view["source"]["kind"] == "recorded_config"
    assert feature(view, "supervision_handoff")["state"] == "unknown"
    assert feature(view, "detection_verification")["state"] == "unknown"
    assert feature(view, "persistent_python")["state"] == "unknown"


def test_compiled_backend_removal_does_not_leave_base_feature_enabled(tmp_path):
    root, manifest = run(
        tmp_path,
        "EmbodiedEVO",
        {
            "composition": {
                "roles": {"execution": "executor"},
                "components": {
                    "executor": {
                        "implementation": "code",
                        "execution": {"code_session": {"phase": "playground"}},
                    }
                },
                "overrides": {"components": {"execution": {"settings": {"code_session": None}}}},
            }
        },
    )
    view = projection.capabilities(root, manifest)
    assert feature(view, "persistent_python")["state"] == "unknown"
    assert role(view, "execution")["implementations"] == []


def test_actual_learning_flags_override_preset_at_different_paths(tmp_path):
    root, manifest = run(tmp_path, "HarnessVLA", {"learning": {"summarize_experience": True}})
    view = projection.capabilities(root, manifest)
    assert role(view, "learning")["state"] == "enabled"
    assert feature(view, "experience_distillation")["state"] == "enabled"


def test_sampled_evidence_activates_role_and_has_event_links(tmp_path):
    root, manifest = run(tmp_path, episodes=["a", "b"])
    directory = root / "episodes" / "a"
    directory.mkdir(parents=True)
    (directory / "runtime.jsonl").write_text(json.dumps(event()) + "\n")
    (directory / "llm.jsonl").write_text(
        json.dumps(event("input-1", "request.submitted", "llm")) + "\n"
    )
    view = projection.capabilities(root, manifest, "a")
    plan = feature(view, "plans_recovery")
    assert plan["state"] == "enabled" and plan["evidence_count"] == 1
    assert plan["evidence"][0]["event_id"] == "event-1"
    # A model request proves that input exists, not who assembled that input.
    assert role(view, "context")["implementations"] == []
    assert (
        feature(projection.capabilities(root, manifest, "b"), "plans_recovery")["state"]
        == "unknown"
    )


def test_missing_benchmark_score_does_not_become_success_or_online_verifier(tmp_path):
    root, manifest = run(tmp_path)
    (root / "result.json").write_text(
        json.dumps(
            {
                "execution": {"status": "completed"},
                "task": {"success": None},
                "metrics": {"duration_ms": 200},
            }
        )
    )
    view = projection.capabilities(root, manifest)
    assert feature(view, "task_cost_metrics")["state"] == "enabled"
    assert feature(view, "detection_verification")["state"] == "unknown"
    assert "unreported values remain unknown" in feature(view, "task_cost_metrics")["summary"]


def test_malformed_records_are_bounded_and_reported(tmp_path, monkeypatch):
    root, manifest = run(tmp_path, episodes=["a"])
    directory = root / "episodes" / "a"
    directory.mkdir(parents=True)
    rows = [event(f"event-{index}") for index in range(10)]
    (directory / "runtime.jsonl").write_text(
        "invalid json\n" + "\n".join(json.dumps(row) for row in rows) + "\n" + '{"partial":'
    )
    monkeypatch.setattr(projection, "MAX_EVIDENCE_EVENTS", 3)
    view = projection.capabilities(root, manifest)
    assert view["evidence_scope"]["truncated"]
    assert feature(view, "plans_recovery")["evidence_count"] == 3
    assert len(view["errors"]) == 1


def test_configuration_limits_and_symlink_boundaries(tmp_path):
    root, manifest = run(tmp_path, config={})
    outside = tmp_path / "outside.json"
    outside.write_text('{"api_key":"private-value"}')
    (root / "config.json").unlink()
    (root / "config.json").symlink_to(outside)
    view = projection.capabilities(root, manifest)
    assert "symbolic link" in view["errors"][0]["error"]
    assert "private-value" not in json.dumps(view)
    (root / "config.json").unlink()
    (root / "config.json").write_bytes(b" " * (projection.MAX_CONFIG + 1))
    assert "display limit" in projection.capabilities(root, manifest)["errors"][0]["error"]
    with pytest.raises(ValueError, match="Unknown episode"):
        projection.capabilities(root, manifest, "../outside")


def test_unsafe_yaml_and_invalid_composition_do_not_execute_or_claim_preset(tmp_path):
    root, manifest = run(tmp_path)
    (root / "config.yaml").write_text(
        "!!python/object/apply:os.system ['touch /tmp/ui4-should-not-exist']"
    )
    assert projection.capabilities(root, manifest)["errors"]
    (root / "config.yaml").write_text("roles: {learning: missing}\ncomponents: {}")
    view = projection.capabilities(root, manifest)
    assert role(view, "learning")["state"] == "unknown"
    assert "Invalid functional role binding" in view["errors"][0]["error"]


def test_ui4_static_routes_are_additive_and_explicit():
    assert VERSIONED_STATIC["/ui4/"] == "ui4/index.html"
    assert VERSIONED_STATIC["/ui4/app.js"] == "ui4/app.js"
    assert VERSIONED_STATIC["/ui2/"] == "ui2/index.html"
    assert "/ui4/../../config.yaml" not in VERSIONED_STATIC


def test_canonical_interactions_are_read_without_modification(tmp_path):
    root, manifest = run(tmp_path, episodes=["a"])
    manifest["recording"]["storage"] = LAYOUT
    directory = root / "episodes" / "a" / "runtime"
    directory.mkdir(parents=True)
    path = directory / "000001-plan_updated.json"
    content = json.dumps(pack_interaction([event()]))
    path.write_text(content)
    view = projection.capabilities(root, manifest)
    assert feature(view, "plans_recovery")["evidence_count"] == 1
    assert path.read_text() == content


def test_http_capability_route_is_readonly_and_rejects_unknown_episode(tmp_path):
    run(tmp_path, "RoboICL")
    with DashboardServer(tmp_path, 0) as server:
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        connection = HTTPConnection("127.0.0.1", server.server_port, timeout=5)
        try:
            connection.request("GET", "/api/capabilities?run=run")
            response = connection.getresponse()
            body = json.loads(response.read())
            assert response.status == 200 and body["method"]["label"] == "RoboICL"
            connection.request("GET", "/api/capabilities?run=run&episode=../private")
            response = connection.getresponse()
            assert response.status == 400
            response.read()
            connection.request("POST", "/api/capabilities?run=run")
            response = connection.getresponse()
            assert response.status == 405
            response.read()
        finally:
            connection.close()
            server.shutdown()
            worker.join(timeout=5)
