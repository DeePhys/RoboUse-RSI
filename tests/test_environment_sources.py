import importlib.util
import subprocess
from pathlib import Path

import pytest


@pytest.fixture
def installer(tmp_path, monkeypatch):
    filename = Path(__file__).resolve().parents[1] / "environment/prepare_sources.py"
    spec = importlib.util.spec_from_file_location("prepare_sources", filename)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.setattr(module, "ROOT", tmp_path / "project")
    return module


def test_prepare_fetches_pin_and_preserves_existing_changes(installer, tmp_path):
    upstream = tmp_path / "upstream"
    subprocess.run(["git", "init", "-q", upstream], check=True)
    (upstream / "file").write_text("upstream")
    installer.git(upstream, "add", "file")
    installer.git(
        upstream, "-c", "user.email=t@example.org", "-c", "user.name=Test", "commit", "-qm", "pin"
    )
    pin = installer.output(upstream, "rev-parse", "HEAD")
    source = {"commit": pin, "url": upstream.as_uri(), "path": "third_party/example"}
    installer.prepare("example", source)
    target = installer.ROOT / source["path"]
    (target / "file").write_text("local edits")
    installer.prepare("example", source)
    with pytest.raises(ValueError, match="expected"):
        installer.prepare("example", {**source, "commit": "0" * 40})
    assert (target / "file").read_text() == "local edits"
    assert installer.output(target, "rev-parse", "HEAD") == pin


def test_failed_fetch_does_not_leave_partial_checkout(installer, tmp_path):
    source = {
        "commit": "0" * 40,
        "url": (tmp_path / "missing").as_uri(),
        "path": "third_party/example",
    }
    with pytest.raises(subprocess.CalledProcessError):
        installer.prepare("example", source)
    assert list((installer.ROOT / "third_party").iterdir()) == []


@pytest.mark.parametrize(
    ("target", "requirements"),
    [
        ("libero-policy", "libero-policy-resolved.txt"),
        ("robodojo-tools", "reference-policy-resolved.txt"),
    ],
)
def test_source_groups_prepare_every_editable_dependency(installer, target, requirements):
    environment = installer.MANIFESTS.parent
    packages = installer.packages()
    roots = [Path(packages[name]["path"]) for name in installer.TARGETS[target]]
    for line in (environment / "policies" / requirements).read_text().splitlines():
        if line.startswith("-e ") and line != "-e .":
            path = Path(line.removeprefix("-e "))
            assert any(path.is_relative_to(root) for root in roots), path
