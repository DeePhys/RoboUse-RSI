"""Versioned workspaces are additive and show only bounded, recorded research data."""

import hashlib
import json
import threading
from http.client import HTTPConnection
from urllib.parse import urlencode

import pytest

from openrsi.core.recording import SCHEMA_VERSION
from openrsi.ui.research import MAX_JSON, MAX_PREVIEW, ResearchCampaigns
from openrsi.ui.server import DashboardServer


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value))


@pytest.fixture
def campaign(tmp_path):
    directory = tmp_path / "transfer-study"
    config = {
        "experiment": {"name": "real-transfer-study"},
        "knowledge": {"shared": "skills_lessons"},
        "stages": [
            {
                "name": "explore",
                "executor": "agent",
                "config": {
                    "method": {"name": "embodied_evo"},
                    "experiment": {"benchmark": "robodojo", "task": "pack", "seed": 0},
                },
                "knowledge": {"name": "shared", "access": "write"},
            },
            {"name": "freeze", "freeze": "shared"},
            {
                "name": "test",
                "executor": "agent",
                "config": {
                    "method": {"name": "embodied_evo"},
                    "experiment": {"benchmark": "robodojo", "task": "pack", "seed": 1},
                },
                "knowledge": {"name": "shared", "access": "read"},
            },
        ],
    }
    trials = []
    for stage, success in (("explore", False), ("test", True)):
        trial = directory / "trials" / f"{stage}-001"
        write_json(
            trial / "manifest.json",
            {
                "schema_version": SCHEMA_VERSION,
                "run_id": stage,
                "name": "pack",
                "run_label": trial.name,
                "experiment": {
                    "name": "pack",
                    "benchmark": "robodojo",
                    "task": "pack-objects",
                    "method": "embodied-evo",
                    "seed": 1 if stage == "test" else 0,
                },
                "created_at": "2026-11-19T10:00:00+00:00",
            },
        )
        write_json(trial / "result.json", {"updated_at": "2026-11-19T10:00:42+00:00"})
        trials.append(
            {
                "stage": stage,
                "attempt": 0,
                "directory": str(trial),
                "success": success,
                "status": "completed",
                "result": {"success": success},
            }
        )
    files = {"lessons/packing.md": "Use the observed box opening as the placement target."}
    digest = hashlib.sha256(
        json.dumps(files, sort_keys=True, ensure_ascii=True).encode()
    ).hexdigest()
    publication = {
        "name": "shared",
        "protocol": "skills_lessons",
        "sha256": digest,
        "files": sorted(files),
        "sources": [trials[0]["directory"]],
    }
    write_json(directory / "campaign-config.json", config)
    write_json(
        directory / "campaign.json",
        {
            "status": "completed",
            "trials": trials,
            "publications": [publication],
            "evaluation": {"trials": 1, "scored": 1, "successes": 1, "success_rate": 1.0},
        },
    )
    write_json(
        directory / "knowledge/shared/snapshot.json",
        {"protocol": "skills_lessons", "sha256": digest, "files": sorted(files)},
    )
    write_json(
        directory / "knowledge/shared/frozen/knowledge.json",
        {"protocol": "workspace-session-v1", "sha256": digest, "files": files},
    )
    return directory


def request(server, path):
    connection = HTTPConnection("127.0.0.1", server.server_port, timeout=5)
    connection.request("GET", path)
    response = connection.getresponse()
    result = response.status, response.read()
    connection.close()
    return result


@pytest.fixture
def http(tmp_path):
    with DashboardServer(tmp_path, port=0) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        yield server
        server.shutdown()
        thread.join(timeout=5)


def test_versioned_static_routes_preserve_original_workspace(http, tmp_path, monkeypatch):
    from openrsi.ui import server as server_module

    original = (server_module.STATIC / "index.html").read_bytes()
    assert request(http, "/") == (200, original)
    assets = tmp_path / "static"
    for version in ("ui2", "ui3"):
        for name in ("index.html", "app.js", "style.css"):
            path = assets / version / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(f"{version}/{name}")
    for name in ("data.js", "common.css"):
        path = assets / "ui-shared" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(name)
    monkeypatch.setattr(server_module, "STATIC", assets)
    for version in ("ui2", "ui3"):
        assert request(http, f"/{version}/") == (200, f"{version}/index.html".encode())
        for name in ("index.html", "app.js", "style.css"):
            assert request(http, f"/{version}/{name}")[0] == 200
    assert request(http, "/ui-shared/data.js")[0] == 200
    assert request(http, "/ui-shared/common.css")[0] == 200
    for path in (
        "/ui2/../index.html",
        "/ui3/%2e%2e/index.html",
        "/ui2/anything.js",
        "/ui3/campaign-config.json",
        "/ui-shared/../app.js",
    ):
        assert request(http, path)[0] == 404


def test_research_projects_actual_trials_snapshots_and_evaluation(campaign):
    reader = ResearchCampaigns(campaign.parent)
    listing = reader.discover()
    assert not listing["errors"] and not listing["truncated"]
    assert listing["campaigns"][0]["name"] == "real-transfer-study"
    detail = reader.detail("transfer-study")
    assert [row["phase"] for row in detail["trials"]] == ["playground", "test"]
    assert [row["success"] for row in detail["trials"]] == [False, True]
    assert detail["trials"][1]["duration_s"] == 42
    assert detail["trials"][1]["url"] == "/ui2/?run=transfer-study%2Ftrials%2Ftest-001"
    assert detail["trials"][1]["task"] == "pack-objects"
    publication = detail["publications"][0]
    assert publication["frozen"] and publication["integrity"] == "verified"
    assert publication["sources"] == ["transfer-study/trials/explore-001"]
    assert publication["files"][0]["content"].startswith("Use the observed")
    assert detail["evaluation"]["success_rate"] == 1.0
    assert "baseline" not in detail["evaluation"]
    assert not detail["errors"]


def test_research_http_and_missing_data_are_explicit(http, campaign):
    status, body = request(http, "/api/research")
    assert status == 200 and len(json.loads(body)["campaigns"]) == 1
    status, body = request(http, "/api/research?campaign=transfer-study")
    assert status == 200 and json.loads(body)["trials"][1]["success"] is True
    assert request(http, "/api/research?campaign=unknown")[0] == 404
    for key in ("../", "/etc", "transfer-study/../transfer-study"):
        assert request(http, "/api/research?" + urlencode({"campaign": key}))[0] == 400
    report = json.loads((campaign / "campaign.json").read_text())
    report.pop("evaluation")
    report["publications"] = []
    write_json(campaign / "campaign.json", report)
    detail = ResearchCampaigns(campaign.parent).detail("transfer-study")
    assert detail["evaluation"] is None and detail["publications"] == []


def test_snapshot_tampering_never_claims_frozen_integrity(campaign):
    path = campaign / "knowledge/shared/frozen/knowledge.json"
    bundle = json.loads(path.read_text())
    bundle["files"]["lessons/packing.md"] = "tampered"
    write_json(path, bundle)
    publication = ResearchCampaigns(campaign.parent).detail("transfer-study")["publications"][0]
    assert not publication["frozen"] and publication["integrity"] == "mismatch"


def test_campaign_paths_symlinks_and_oversized_metadata_are_bounded(campaign, tmp_path):
    reader = ResearchCampaigns(campaign.parent)
    outside = tmp_path / "outside.json"
    outside.write_text('{"private":true}')
    original = campaign / "campaign.json"
    saved = original.read_bytes()
    original.unlink()
    original.symlink_to(outside)
    with pytest.raises(ValueError, match="symlink"):
        reader.detail("transfer-study")
    original.unlink()
    original.write_bytes(b" " * (MAX_JSON + 1))
    assert "display limit" in reader.discover()["errors"][0]["error"]
    original.write_bytes(saved)
    report = json.loads(saved)
    report["trials"][0]["directory"] = str(tmp_path)
    write_json(original, report)
    detail = reader.detail("transfer-study")
    assert len(detail["trials"]) == 1
    assert "leaves its campaign" in detail["errors"][0]["error"]


def test_active_trial_keeps_unscored_status_without_fabricated_duration(campaign):
    path = campaign / "campaign.json"
    report = json.loads(path.read_text())
    active = report["trials"].pop()
    report["active"] = {k: active[k] for k in ("stage", "attempt", "directory")}
    report["status"] = "running"
    report.pop("evaluation")
    write_json(path, report)
    detail = ResearchCampaigns(campaign.parent).detail("transfer-study")
    active = detail["trials"][-1]
    assert active["active"] and active["status"] == "running"
    assert active["success"] is None and "duration_s" not in active
    assert detail["evaluation"] is None


def test_malformed_campaign_config_has_a_json_error(http, campaign):
    write_json(campaign / "campaign-config.json", {"stages": None})
    status, body = request(http, "/api/research?campaign=transfer-study")
    assert status == 400
    assert "stages must be a list" in json.loads(body)["error"]


def test_experience_corpus_uses_its_actual_hashed_files(campaign):
    root = campaign / "knowledge/memory"
    content = "# Observed contact\nA real recorded fixture lesson."
    files = {"global/contact.md": hashlib.sha256(content.encode()).hexdigest()}
    digest = hashlib.sha256(json.dumps(files, sort_keys=True).encode()).hexdigest()
    write_json(
        root / "snapshot.json",
        {"protocol": "experience_corpus", "sha256": digest, "files": files},
    )
    target = root / "frozen/global/contact.md"
    target.parent.mkdir(parents=True)
    target.write_text(content)
    report_path = campaign / "campaign.json"
    report = json.loads(report_path.read_text())
    report["publications"].append(
        {"name": "memory", "protocol": "experience_corpus", "sha256": digest, "files": files}
    )
    write_json(report_path, report)
    publication = ResearchCampaigns(campaign.parent).detail("transfer-study")["publications"][1]
    assert publication["frozen"]
    assert publication["files"][0]["content"] == content
    target.write_text("Changed after freezing")
    publication = ResearchCampaigns(campaign.parent).detail("transfer-study")["publications"][1]
    assert not publication["frozen"]


def test_knowledge_preview_is_bounded_and_snapshot_symlinks_are_rejected(campaign):
    root = campaign / "knowledge/shared"
    files = {"lessons/packing.md": "x" * (MAX_PREVIEW + 100)}
    digest = hashlib.sha256(
        json.dumps(files, sort_keys=True, ensure_ascii=True).encode()
    ).hexdigest()
    snapshot = root / "snapshot.json"
    bundle = root / "frozen/knowledge.json"
    write_json(snapshot, {"protocol": "skills_lessons", "sha256": digest, "files": sorted(files)})
    write_json(bundle, {"protocol": "workspace-session-v1", "sha256": digest, "files": files})
    report_path = campaign / "campaign.json"
    report = json.loads(report_path.read_text())
    report["publications"][0].update(sha256=digest, files=sorted(files))
    write_json(report_path, report)
    reader = ResearchCampaigns(campaign.parent)
    publication = reader.detail("transfer-study")["publications"][0]
    assert publication["frozen"]
    assert len(publication["files"][0]["content"]) == MAX_PREVIEW
    assert publication["files"][0]["truncated"]
    saved = bundle.read_bytes()
    bundle.unlink()
    target = campaign / "other-knowledge.json"
    target.write_bytes(saved)
    bundle.symlink_to(target)
    detail = reader.detail("transfer-study")
    assert detail["publications"] == []
    assert "symlink" in detail["errors"][0]["error"]
