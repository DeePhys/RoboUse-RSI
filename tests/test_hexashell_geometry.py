"""Missing or incompatible robot geometry must fail before an episode starts."""

import hashlib
import json

import pytest

from robouse_rsi.config import robot_geometry


@pytest.fixture
def geometry(tmp_path, monkeypatch):
    root = tmp_path / "installed geometry"
    root.mkdir()
    contents = {"X5A.urdf": b"<robot/>", "robot_model.npz": b"fixture mesh data"}
    manifest = tmp_path / "manifest.json"
    manifest.write_text(
        json.dumps(
            [
                {"path": name, "size": len(data), "sha256": hashlib.sha256(data).hexdigest()}
                for name, data in contents.items()
            ]
        )
    )
    monkeypatch.setattr(robot_geometry, "ASSET_MANIFEST", manifest)
    monkeypatch.setattr(robot_geometry, "ROBOT_MODEL_ROOT", root)
    return root, contents


def test_missing_assets_error_names_both_files_and_install_command(geometry):
    root, _ = geometry
    with pytest.raises(FileNotFoundError) as exc:
        robot_geometry.check_robot_geometry()
    detail = str(exc.value)
    assert "X5A.urdf" in detail and "robot_model.npz" in detail
    assert "python -m robouse_rsi assets download" in detail
    assert f"--destination '{root}'" in detail


def test_urdf_alone_cannot_pass_preflight(geometry):
    root, contents = geometry
    (root / "X5A.urdf").write_bytes(contents["X5A.urdf"])
    with pytest.raises(FileNotFoundError, match="missing: .*robot_model.npz"):
        robot_geometry.check_robot_geometry()


def test_mismatched_geometry_fails_even_with_same_file_size(geometry):
    root, contents = geometry
    for name, data in contents.items():
        (root / name).write_bytes(data)
    (root / "robot_model.npz").write_bytes(b"x" * len(contents["robot_model.npz"]))
    with pytest.raises(ValueError, match="mismatch: .*robot_model.npz"):
        robot_geometry.check_robot_geometry()


def test_verified_pair_reports_explicit_geometry_provenance(geometry, tmp_path):
    _, contents = geometry
    selected = tmp_path / "selected geometry"
    selected.mkdir()
    for name, data in contents.items():
        (selected / name).write_bytes(data)
    result = robot_geometry.check_robot_geometry(selected)
    assert result["geometry_ready"] is True
    assert result["robot_model_root"] == str(selected)
    assert set(result["geometry"]) == set(contents)
    assert result["geometry"]["X5A.urdf"]["path"] == str(selected / "X5A.urdf")
