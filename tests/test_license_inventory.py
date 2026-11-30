"""License inventory covers registered integrations and survives source redistribution."""

import ast
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def load(path):
    return json.loads((ROOT / path).read_text())


def assigned_literal(path, name):
    module = ast.parse((ROOT / path).read_text())
    for node in module.body:
        if isinstance(node, ast.Assign) and any(
            isinstance(target, ast.Name) and target.id == name for target in node.targets
        ):
            if isinstance(node.value, ast.Dict):
                return {ast.literal_eval(key) for key in node.value.keys}
            return set(ast.literal_eval(node.value))
    raise AssertionError(f"No {name} assignment in {path}")


def test_registered_integrations_and_asset_manifests_are_covered():
    inventory = load("docs/provenance/license-inventory.json")
    ids = [entry["id"] for entry in inventory["entries"]]
    assert len(ids) == len(set(ids)), "Inventory IDs must be unique"
    assert set(inventory["policies"]) == assigned_literal(
        "robouse_rsi/config/policies.py", "POLICIES"
    )
    assert set(inventory["benchmarks"]) == assigned_literal(
        "robouse_rsi/integrations/benchmarks/loading.py", "BENCHMARKS"
    )
    methods = {
        path.name
        for path in (ROOT / "robouse_rsi/methods").iterdir()
        if (path / "README.md").is_file() and path.name not in {"example", "examples"}
    }
    assert set(inventory["methods"]) == methods
    assert set(inventory["asset_manifests"]) == {
        path.name for path in (ROOT / "robouse_rsi/assets/manifests").glob("*.json")
    }
    for section in ("methods", "benchmarks", "policies", "asset_manifests"):
        for references in inventory[section].values():
            assert references and set(references) <= set(ids)
    for issue in inventory["open_items"]:
        assert set(issue["entries"]) <= set(ids)
        assert issue["required"]


def test_adapted_sources_keep_licenses_notices_and_current_paths():
    notices = (ROOT / "THIRD_PARTY_NOTICES.md").read_text()
    for source in load("docs/provenance/integration-sources.json")["sources"]:
        license_file = ROOT / source["license_file"]
        assert hashlib.sha256(license_file.read_bytes()).hexdigest() == source["license_sha256"]
        assert source["modifications"]
        assert source["locations"]
        for location in source["locations"]:
            assert (ROOT / location).exists(), location
        anchor = source["notice"].split("#")[1]
        assert f'id="{anchor}"' in notices
        if source["revision"] is None:
            assert source["revision_status"], (
                "Missing revisions must not be silently assumed verified"
            )
        for exception in source.get("license_exceptions", []):
            assert (ROOT / exception["license_file"]).is_file()
            assert set(exception["locations"]) <= set(source["locations"])


def test_distributed_evidence_is_intact_and_open_items_remain_explicit():
    inventory = load("docs/provenance/license-inventory.json")
    issues = {ref for item in inventory["open_items"] for ref in item["entries"]}
    for entry in inventory["entries"]:
        assert entry["distribution"]
        if entry["status"] in {"unverified", "needs-clarification"}:
            assert entry["id"] in issues
        for evidence in entry["evidence"]:
            # Externally installed sources/venvs are not required in a fresh clone.
            path = evidence.get("path", "")
            if path.startswith(("third_party/", ".venv/", ".venvs/")) or not path:
                continue
            assert (ROOT / path).exists(), path
            if "sha256" in evidence:
                assert hashlib.sha256((ROOT / path).read_bytes()).hexdigest() == evidence["sha256"]
