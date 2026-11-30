"""Reference CLI isolation, atomic preparation and refusal of changed experiment code."""

import json
import subprocess

import pytest
from external_assets import asset_file

from robouse_rsi.cli.main import main
from robouse_rsi.reproduction import runtime


@pytest.fixture
def release(tmp_path, monkeypatch):
    repository = tmp_path / "repository"
    repository.mkdir()
    subprocess.run(["git", "init", "--quiet", str(repository)], check=True)
    (repository / "controller.py").write_text("original\n")
    subprocess.run(["git", "-C", str(repository), "add", "."], check=True)
    subprocess.run(
        [
            "git",
            "-C",
            str(repository),
            "-c",
            "user.name=Test",
            "-c",
            "user.email=test@example.com",
            "commit",
            "--quiet",
            "-m",
            "Fixture",
        ],
        check=True,
    )
    commit = runtime.git(repository, "rev-parse", "HEAD")
    data = tmp_path / "release"
    data.mkdir()
    overlay = data / "controller.txt"
    overlay.write_text("evaluated\n")
    files = data / "files.json"
    package = repository / "reference_cli"
    package.mkdir()
    entry = package / "__main__.py"
    entry.write_text("")
    # Include the original executable entry in the verified overlay.
    (data / "entry.py").write_bytes(entry.read_bytes())
    files.write_text(
        json.dumps(
            {
                "controller.py": runtime.digest(overlay),
                "reference_cli/__main__.py": runtime.digest(entry),
            }
        )
    )
    spec = {
        "runtime": {
            "repository": str(repository),
            "commit": commit,
            "files": "files.json",
            "files_sha256": runtime.digest(files),
            "overlay": {"controller.py": "controller.txt", "reference_cli/__main__.py": "entry.py"},
        },
        "sources": {
            name: {"path": "third_party/" + name, "repository": str(repository), "commit": commit}
            for name in ("pyrualean", "hexashell", "rpent")
        },
        "compatibility": {},
        "configurations": {
            "pyrualean-robocasa": {
                "source": "pyrualean",
                "settings": {"archive_api_responses": True},
            }
        },
    }
    (data / "configurations.json").write_text(json.dumps(spec.pop("configurations")))
    (data / "manifest.json").write_text(json.dumps(spec))
    monkeypatch.setattr(runtime, "DATA", data)
    return tmp_path / "prepared"


def test_prepare_materializes_evaluated_code_and_pinned_dependencies(release):
    result = runtime.prepare(release, robocasa=True)
    assert (release / "controller.py").read_text() == "evaluated\n"
    assert result["verified_runtime_files"] == 2
    assert result["sources"] == ["pyrualean", "hexashell", "rpent"]
    assert runtime.verify(release, method="pyrualean", robot="robocasa") == result
    settings = json.loads((release / "reproduction-configs/pyrualean-robocasa.json").read_text())
    assert settings["source_root"] == str(release / "third_party/pyrualean")
    assert settings["archive_api_responses"] is True


def test_prepare_refuses_existing_directory_and_cleans_failed_checkout(release, monkeypatch):
    release.mkdir()
    marker = release / "keep.txt"
    marker.write_text("existing")
    with pytest.raises(FileExistsError):
        runtime.prepare(release)
    assert marker.read_text() == "existing"
    destination = release.parent / "failed"

    def fail(root, *args):
        root.mkdir()
        (root / "partial").write_text("partial")
        raise RuntimeError("network unavailable")

    monkeypatch.setattr(runtime, "checkout", fail)
    with pytest.raises(RuntimeError, match="network unavailable"):
        runtime.prepare(destination)
    assert not destination.exists()
    assert not list(release.parent.glob(".robouse-rsi-reference-*"))


@pytest.mark.parametrize("modified", ["controller.py", "third_party/pyrualean/controller.py"])
def test_verify_refuses_changed_code_before_starting_a_model(release, modified, monkeypatch):
    runtime.prepare(release, robocasa=True)
    (release / modified).write_text("changed\n")
    monkeypatch.setattr(
        runtime, "run_process", lambda *args, **kwargs: pytest.fail("started model")
    )
    with pytest.raises(ValueError, match="snapshot|clean"):
        runtime.run(release, "pyrualean", ["--robot", "robocasa"])


def test_missing_benchmark_sources_fail_before_launch(release):
    runtime.prepare(release)
    with pytest.raises(ValueError, match="--robocasa"):
        runtime.verify(release, method="pyrualean", robot="robocasa")
    with pytest.raises(ValueError, match="--robodojo"):
        runtime.verify(release, method="hexashell")


def test_cli_uses_frozen_namespace_preserves_paths_and_propagates_failure(release, monkeypatch):
    runtime.prepare(release, robocasa=True)
    caller = release.parent / "caller with spaces"
    caller.mkdir()
    monkeypatch.chdir(caller)
    monkeypatch.setenv("PYTHONPATH", "/wrong/merged-runtime")
    monkeypatch.setenv("PYTHONHOME", "/wrong/python-home")
    observed = {}

    def launch(command, *, cwd, env):
        observed.update(command=command, cwd=cwd, env=env)
        (caller / "episode").mkdir()
        return 7

    monkeypatch.setattr(runtime, "run_process", launch)
    code = main(
        [
            "reproduce",
            "pyrualean",
            "--root",
            str(release),
            "--python",
            "venv/bin/python",
            "--",
            "--robot",
            "robocasa",
            "--config=config.json",
            "--output",
            "episode",
        ]
    )
    assert code == 7
    assert observed["cwd"] == release
    assert observed["env"]["PYTHONPATH"] == str(release)
    assert "PYTHONHOME" not in observed["env"]
    assert observed["command"] == [
        str(caller / "venv/bin/python"),
        "-m",
        "reference_cli",
        "pyrualean",
        "--robot",
        "robocasa",
        "--config=" + str(caller / "config.json"),
        "--output",
        str(caller / "episode"),
    ]
    receipt = json.loads((caller / "episode/reference-runtime.json").read_text())
    assert receipt["returncode"] == 7
    assert receipt["source_manifest_sha256"] == runtime.manifest()["runtime"]["files_sha256"]


def test_external_source_inventory_matches_the_recorded_robocasa_deployment():
    asset_file("robouse_rsi/reproduction/data/manifest.json")
    spec = runtime.manifest()
    assert spec["runtime"]["files_sha256"] == (
        "cc3c74ac40535f7b3c438daeecdcb23a2212e374f3feb383d9cdb3481e85eb43"
    )
    files = runtime.file_manifest(spec["runtime"])
    assert len(files) == 621
    for name, payload in spec["runtime"]["overlay"].items():
        assert runtime.digest(runtime.DATA / payload) == files[name]
    for component in spec["compatibility"].values():
        assert runtime.digest(runtime.DATA / component["patch"]) == component["patch_sha256"]


def test_preview_does_not_write_into_an_existing_output(release, monkeypatch):
    runtime.prepare(release, robocasa=True)
    output = release.parent / "existing-episode"
    output.mkdir()
    (output / "result.json").write_text("preserved")
    monkeypatch.setattr(runtime, "run_process", lambda *args, **kwargs: 0)
    assert (
        runtime.run(
            release,
            "pyrualean",
            [
                "--robot",
                "robocasa",
                "--output",
                str(output),
                "--dry-run",
            ],
        )
        == 0
    )
    assert sorted(path.name for path in output.iterdir()) == ["result.json"]
    assert (output / "result.json").read_text() == "preserved"


def test_verify_requires_the_method_source_even_with_robocasa(release):
    runtime.prepare(release, robocasa=True)
    path = release / runtime.RECEIPT
    receipt = json.loads(path.read_text())
    receipt["sources"].remove("pyrualean")
    path.write_text(json.dumps(receipt))
    with pytest.raises(ValueError, match="pyrualean"):
        runtime.verify(release, method="pyrualean", robot="robocasa")


def test_existing_episode_receipt_is_preserved(release, monkeypatch):
    runtime.prepare(release, robocasa=True)
    output = release.parent / "existing"
    output.mkdir()
    receipt = output / "reference-runtime.json"
    receipt.write_text("old run")
    monkeypatch.setattr(runtime, "run_process", lambda *a, **kw: pytest.fail("relaunched"))
    with pytest.raises(FileExistsError, match="new directory"):
        runtime.run(release, "pyrualean", ["--robot", "robocasa", "--output", str(output)])
    assert receipt.read_text() == "old run"


def test_two_launches_cannot_claim_the_same_output(release, monkeypatch):
    runtime.prepare(release, robocasa=True)
    output = release.parent / "episode"
    args = ["--robot", "robocasa", "--output", str(output)]

    def launch(command, **kwargs):
        with pytest.raises(FileExistsError, match="already in use"):
            runtime.run(release, "pyrualean", args)
        output.mkdir()
        return 0

    monkeypatch.setattr(runtime, "run_process", launch)
    assert runtime.run(release, "pyrualean", args) == 0
    assert json.loads((output / "reference-runtime.json").read_text())["returncode"] == 0
