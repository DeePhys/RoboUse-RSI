"""Regression coverage for missing visual resources in pinned layout subsets."""

import subprocess

import pytest

from assets.preparation.prepare_robodojo import ensure_asset_tree, layout_assets
from robouse_rsi.integrations.benchmarks.robodojo.materials import (
    layout_visual_assets,
    validate_layout_visual_assets,
)

MATERIAL = "Assets/Material/Garment/train/Leather020_1K_JPG.usd"


def scene(path="$Robodojo_ASSETS/Material/Garment/train/Leather020_1K_JPG.usd"):
    return {
        "Room": {"default": "room"},
        "Table": {"default": "table"},
        "Ground": {"materials": {"default": "floor"}},
        "Background": {"category_name": "studio.hdr"},
        "Garment": {"Top_Long": [{"category_idx": 9, "visual": {"visual_usd_path": path}}]},
    }


def test_garment_subset_includes_override_and_texture_bundle():
    prefixes, exact = layout_assets(scene())
    assert MATERIAL in exact
    assert "Assets/Material/Garment/train/" in prefixes
    assert "Assets/Object/RoboDojo/Garment/Top_Long/00009/" in prefixes
    assert any(
        "Assets/Material/Garment/train/Leather020_1K-JPG/Roughness.jpg".startswith(p)
        for p in prefixes
    )


def test_visual_material_absence_and_lfs_stub_fail_preflight(tmp_path):
    with pytest.raises(FileNotFoundError, match="visual material"):
        validate_layout_visual_assets(tmp_path, scene())
    p = tmp_path / MATERIAL
    p.parent.mkdir(parents=True)
    p.write_text("version https://git-lfs.github.com/spec/v1\noid sha256:abc\nsize 20\n")
    with pytest.raises(ValueError, match="LFS pointer"):
        validate_layout_visual_assets(tmp_path, scene())
    p.write_text("#usda 1.0\n")
    assert validate_layout_visual_assets(tmp_path, scene()) == [MATERIAL]


@pytest.mark.parametrize("path", ["$Robodojo_ASSETS/../secret.usd", "/tmp/other.usd"])
def test_visual_reference_cannot_escape_pinned_tree(path):
    with pytest.raises(ValueError):
        layout_visual_assets(scene(path))


def test_geometry_mdl_override_is_also_included():
    value = {
        "Geometry": {
            "item": [{"visual": {"visual_mdl_path": "$Robodojo_ASSETS/Material/wood/surface.mdl"}}]
        }
    }
    assert layout_visual_assets(value) == (
        ["Assets/Material/wood/"],
        ["Assets/Material/wood/surface.mdl"],
    )


def test_color_only_visual_needs_no_material_file(tmp_path):
    assert validate_layout_visual_assets(tmp_path, {"visual": {"color": [1, 0, 0]}}) == []


def test_icl_preflight_rejects_material_omitted_from_manifest(tmp_path):
    import hashlib
    import json

    from robouse_rsi.config.paths import ICL_CONFIG_DIR
    from robouse_rsi.runtime.launch.icl import asset_preflight

    layout = tmp_path / "Assets/Eval_Layout/RoboDojo/arx_x5/0/fold_clothes_0.json"
    layout.parent.mkdir(parents=True)
    layout.write_text(json.dumps(scene()))
    material = tmp_path / MATERIAL
    material.parent.mkdir(parents=True)
    material.write_text("#usda 1.0\n")

    def record(path):
        return {
            "path": path.relative_to(tmp_path).as_posix(),
            "size": path.stat().st_size,
            "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        }

    lock = json.loads((ICL_CONFIG_DIR / "data.lock.json").read_text())["assets"]
    manifest = {
        "repo_id": lock["repo_id"],
        "revision": lock["revision"],
        "scope": "explicit-files",
        "files": [record(layout)],
    }
    index = tmp_path / ".robouse-rsi-assets.json"
    index.write_text(json.dumps(manifest))
    with pytest.raises(ValueError, match="outside the asset manifest"):
        asset_preflight(tmp_path, layout)
    manifest["files"].append(record(material))
    index.write_text(json.dumps(manifest))
    assert asset_preflight(tmp_path, layout)["scope"] == "explicit-files"


def test_empty_asset_cache_fetches_pinned_tree_and_reuses_it_offline(tmp_path, monkeypatch):
    upstream = tmp_path / "datasets/RoboDojo-Benchmark/RoboDojo"
    upstream.mkdir(parents=True)
    git = ["git", "-C", str(upstream)]
    subprocess.run([*git, "init", "-q"], check=True)
    (upstream / "layout.json").write_text("{}")
    subprocess.run([*git, "add", "layout.json"], check=True)
    subprocess.run(
        [
            *git,
            "-c",
            "user.name=Test",
            "-c",
            "user.email=test@example.org",
            "-c",
            "commit.gpgsign=false",
            "commit",
            "-qm",
            "layout",
        ],
        check=True,
    )
    revision = subprocess.check_output([*git, "rev-parse", "HEAD"], text=True).strip()
    cache = tmp_path / "cache"
    monkeypatch.setenv("HF_ENDPOINT", tmp_path.as_uri())
    ensure_asset_tree(cache, revision)
    monkeypatch.setenv("HF_ENDPOINT", (tmp_path / "missing").as_uri())
    ensure_asset_tree(cache, revision)
    assert (
        subprocess.check_output(["git", "-C", str(cache), "show", f"{revision}:layout.json"])
        == b"{}"
    )
