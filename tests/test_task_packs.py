"""Optional task code stays outside the distribution and is verified before import."""

import hashlib
import io
import json
import subprocess
import tarfile
from pathlib import Path
from types import SimpleNamespace

import pytest

from robouse_rsi.assets import task_packs as installer
from robouse_rsi.config import task_packs as config


@pytest.fixture
def small_pack(tmp_path, monkeypatch):
    repo = tmp_path / "source"
    repo.mkdir()
    data = {
        "resources/interface/INTERFACE.md": b"Public robot manual",
        "resources/recipes/demo.md": b"A test task recipe",
        "resources/tasks/demo/enabled_tools.txt": b"measure\n",
        "resources/tools/measure/interface.md": b"measure: read a height",
        "code/tools/measure/tool.py": (
            b'TOOL = {"commands": [{"name": "measure", "budget": False}]}\n'
            b'def run(api, name, args): return {"height": 1.0}\n'
        ),
    }
    entries = {}
    for name, content in data.items():
        path = repo / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
        entries[name.split("/", 1)[1]] = content
    digest = hashlib.sha256()
    for name, content in sorted(entries.items()):
        digest.update((name + "\0" + hashlib.sha256(content).hexdigest() + "\n").encode())
    subprocess.run(["git", "init", "--quiet", str(repo)], check=True)
    subprocess.run(["git", "-C", str(repo), "add", "."], check=True)
    subprocess.run(
        [
            "git",
            "-C",
            str(repo),
            "-c",
            "user.name=Test",
            "-c",
            "user.email=test@example.invalid",
            "commit",
            "--quiet",
            "-m",
            "test pack",
        ],
        check=True,
    )
    revision = subprocess.check_output(
        ["git", "-C", str(repo), "rev-parse", "HEAD"], text=True
    ).strip()
    spec = {
        "repository": "https://example.invalid/not-used.git",
        "revision": revision,
        "exports": {"code": ".", "resources": "."},
        "files": len(entries),
        "bytes": sum(map(len, entries.values())),
        "content_sha256": digest.hexdigest(),
    }
    monkeypatch.setattr(installer, "descriptor", lambda name: spec)
    monkeypatch.setattr(config, "descriptor", lambda name="robodojo-shell": spec)
    return repo, spec


def test_offline_pack_loads_tools_without_vendoring_or_network(small_pack, tmp_path, monkeypatch):
    from robouse_rsi.execution.tools.shell_registry import Registry

    repo, spec = small_pack
    target = tmp_path / "installed"
    original = installer.subprocess.run

    def no_network(command, **kwargs):
        assert "fetch" not in command
        return original(command, **kwargs)

    monkeypatch.setattr(installer.subprocess, "run", no_network)
    result = installer.prepare(destination=target, source_repo=repo)
    assert result["revision"] == spec["revision"] and not result["cached"]
    registry = Registry(target, "demo")
    api = SimpleNamespace(over=False, step=0, commands_used=0, sim_time_left=lambda: 5)
    output, code = registry.execute(api, ["robo", "measure"])
    assert code == 0 and output["height"] == 1.0 and api.commands_used == 0
    assert installer.prepare(destination=target, source_repo=repo)["cached"]
    assert config.verify_pack(target)["implementation"] == "robouse_rsi"
    # Executable copies own import caches; the verified source stays unchanged.
    assert not list(target.rglob("__pycache__"))
    execution_root = registry._task_imports.root
    assert list(execution_root.rglob("__pycache__"))
    registry.close()
    assert not execution_root.exists()
    (target / "tools/measure/tool.py").write_text("raise RuntimeError('changed')")
    with pytest.raises(ValueError, match="content mismatch"):
        Registry(target, "demo")


@pytest.mark.parametrize("kind", ["traversal", "symlink", "undeclared", "altered", "oversize"])
def test_invalid_archives_never_publish_partial_packs(small_pack, tmp_path, kind):
    _, spec = small_pack
    archive = tmp_path / "bad.tar"
    names = {
        "traversal": "resources/../../outside",
        "symlink": "resources/link",
        "undeclared": "other/file",
        "altered": "resources/interface/INTERFACE.md",
        "oversize": "resources/large",
    }
    with tarfile.open(archive, "w") as tar:
        entry = tarfile.TarInfo(names[kind])
        data = b"altered" if kind != "oversize" else b"X" * (spec["bytes"] + 1)
        if kind == "symlink":
            entry.type, entry.linkname = tarfile.SYMTYPE, "/etc/passwd"
            tar.addfile(entry)
        else:
            entry.size = len(data)
            tar.addfile(entry, io.BytesIO(data))
    target = tmp_path / "installed"
    with pytest.raises(ValueError):
        installer.prepare(destination=target, archive=archive)
    assert not target.exists() and not (tmp_path / "outside").exists()


def test_missing_pack_is_actionable_and_never_downloaded(tmp_path, monkeypatch):
    from robouse_rsi.config.hexashell import HexaShellConfig
    from robouse_rsi.config.shell_profiles import verify_source

    monkeypatch.setenv("ROBOUSE_RSI_TASK_PACK_ROOT", str(tmp_path / "empty"))
    assert HexaShellConfig().source_root is None
    root = config.pack_root()
    with pytest.raises(FileNotFoundError, match="assets task-pack robodojo-shell"):
        verify_source(root)
    assert not root.exists()


def test_task_implementations_are_not_in_the_core_package():
    root = Path(__file__).resolve().parents[1]
    assert not (root / "robouse_rsi/execution/tools/shell_recipes").exists()
    assert not (root / "robouse_rsi/config/shell_profiles").exists()
    spec = json.loads((root / "robouse_rsi/assets/manifests/task-packs.json").read_text())[
        "robodojo-shell"
    ]
    assert len(spec["revision"]) == 40 and len(spec["content_sha256"]) == 64
    assert spec["files"] > 34


def test_wheel_install_uses_user_cache(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "PROJECT_ROOT", tmp_path / "site-packages")
    monkeypatch.delenv("ROBOUSE_RSI_TASK_PACK_ROOT", raising=False)
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    assert config.pack_root().is_relative_to(tmp_path / "cache/robouse_rsi/task-packs")


def test_subsystem_import_adapter_preserves_source_and_nested_tool_loading(small_pack, tmp_path):
    from robouse_rsi.integrations.hexashell.task_pack import TaskPackImports

    source = tmp_path / "external"
    tool = source / "tools/legacy/tool.py"
    tool.parent.mkdir(parents=True)
    original = (
        "# openrsi.components.actions.shell_motion is a historical source name\n"
        "from openrsi.components.actions.shell_motion import geometry as geo\n"
        "def get_rotation():\n"
        "    from openrsi.components.actions.shell_motion.core import tool_rotation\n"
        "    return geo.rotation_from_rpy_deg(0, 0, 0)\n"
    )
    tool.write_text(original)
    parent = source / "tasks/demo/tool.py"
    parent.parent.mkdir(parents=True)
    parent.write_text(
        "import importlib.util\nfrom pathlib import Path\n"
        'path=Path(__file__).parents[2]/"tools/legacy/tool.py"\n'
        'spec=importlib.util.spec_from_file_location("nested_fixture",path)\n'
        "module=importlib.util.module_from_spec(spec)\nspec.loader.exec_module(module)\n"
        "result=module.get_rotation()\n"
    )
    before = config.content_digest(source)
    adapter = TaskPackImports(source)
    execution_root = adapter.root
    try:
        import runpy

        result = runpy.run_path(str(execution_root / "tasks/demo/tool.py"))["result"]
        assert result.shape == (3, 3)
        assert adapter.provenance()["files"] == ["tools/legacy/tool.py"]
        assert config.content_digest(source) == before
        assert tool.read_text() == original
        assert (
            (execution_root / "tools/legacy/tool.py")
            .read_text()
            .startswith(original.splitlines()[0])
        )
    finally:
        adapter.close()
    assert not execution_root.exists()


def test_task_pack_descriptor_resolves_immutable_export_paths():
    spec = config.descriptor()
    assert "openrsi/components/tools/shell_recipes" in spec["exports"]
    assert spec["revision"] == "fe5dbe73a755d530e1a4f7c2e6e1dff110ccdf72"
