"""Codex attachments in the viewer come from actual call evidence, safely published."""

import json

from PIL import Image

from openrsi.analysis.supervision_compare import build_dashboard_data


def save(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value))


def fixture(tmp_path):
    batch = tmp_path / "runs/batch"
    cell = tmp_path / "runs/trial/lane0/jd-task_s500_ep0"
    window = cell / "w1"
    window.mkdir(parents=True)
    montage = window / "wam_montage.png"
    Image.new("RGB", (2, 2), "blue").save(montage)
    bank = tmp_path / "data/fewshot_bank"
    example = bank / "pi05/task/example/pass.png"
    example.parent.mkdir(parents=True)
    Image.new("RGB", (2, 2), "red").save(example)
    manifest = batch / "manifest.json"
    save(
        manifest,
        {
            "conditions": [
                {
                    "name": "gpt",
                    "directory": "../trial",
                    "status": "running",
                    "config": {"environment": {"FEWSHOT_BANK": str(bank)}},
                }
            ]
        },
    )
    return manifest, cell, montage, example


def test_judge_shows_transmitted_prompt_real_response_and_ordered_attachments(tmp_path):
    manifest, cell, montage, example = fixture(tmp_path)
    (cell / "p_w1.txt").write_text("Original driver prompt")
    (cell / "judge_w1.prompt.txt").write_text("Actual Codex transport prompt")
    save(cell / "judge_w1.json", {"result": '{"verdict":"intervene"}'})
    save(cell / "verdict_w1.json", {"verdict": "ok"})
    save(
        cell / "judge_w1.call.json",
        {
            "transport": "codex",
            "model": "gpt-6-astra",
            "effort": "medium",
            "images": [str(example), str(montage)],
            "status": "completed",
            "usage": {"input_tokens": 100},
        },
    )
    condition = build_dashboard_data(manifest)["conditions"][0]
    assert len(condition["calls"]) == 1
    call = condition["calls"][0]
    assert call["prompt"] == "Actual Codex transport prompt"
    assert call["output"] == {"verdict": "intervene"}
    assert call["metadata"]["driver_output"] == {"verdict": "ok"}
    assert call["metadata"]["model"] == "gpt-6-astra"
    assert [image["name"] for image in call["images"]] == ["pass.png", "wam_montage.png"]
    assert call["complete"] is True
    asset = manifest.parent / call["images"][0]["url"]
    assert asset.is_relative_to(manifest.parent / "assets/fewshot")
    assert asset.read_bytes() == example.read_bytes()
    assert call["images"][1]["url"].startswith("../trial/")
    # Repeated live refreshes reuse the same content-addressed asset.
    build_dashboard_data(manifest)
    assert len(list((manifest.parent / "assets/fewshot").glob("*.png"))) == 1


def test_pending_codex_call_uses_saved_attachment_labels_and_is_not_complete(tmp_path):
    manifest, cell, montage, example = fixture(tmp_path)
    (cell / "judge_w1.prompt.txt").write_text(
        f"[Attached example image 1: {example}]\nCurrent observation: attached image 2.\n"
    )
    (cell / "judge_w1.json").write_text('{"result":')
    (cell / "judge_w1.call.json").write_text('{"model":')
    call = build_dashboard_data(manifest)["conditions"][0]["calls"][0]
    assert call["complete"] is False
    assert [image["name"] for image in call["images"]] == [example.name, montage.name]
    assert all(image["url"] for image in call["images"])


def test_legacy_example_paths_render_but_call_sidecar_never_counts_twice(tmp_path):
    manifest, cell, _, example = fixture(tmp_path)
    (cell / "p_repeat_w1.txt").write_text(f"(example picture, open it: {example})")
    save(cell / "repeat_w1.json", {"result": '{"result":"fixed"}'})
    save(cell / "repeat_w1.call.json", {"model": "gpt-6-astra", "status": "completed"})
    condition = build_dashboard_data(manifest)["conditions"][0]
    assert len(condition["calls"]) == 1
    assert condition["calls"][0]["directory"] == "repeat_w1.json"
    assert condition["calls"][0]["images"][-1]["url"].startswith("assets/fewshot/")


def test_external_attachments_cannot_publish_nonimages_or_escape_bank(tmp_path):
    manifest, cell, _, example = fixture(tmp_path)
    outside = tmp_path / "outside.png"
    Image.new("RGB", (2, 2), "green").save(outside)
    linked = example.with_name("linked.png")
    linked.symlink_to(outside)
    invalid = example.with_name("invalid.png")
    invalid.write_text("This is not an image")
    (cell / "p_w1.txt").write_text("Evidence")
    save(cell / "judge_w1.json", {"result": "saved response"})
    save(
        cell / "judge_w1.call.json",
        {"images": [str(outside), str(linked), str(invalid)], "status": "completed"},
    )
    condition = build_dashboard_data(manifest)["conditions"][0]
    assert all(image["url"] is None for image in condition["calls"][0]["images"])
    assert not (manifest.parent / "assets").exists()
    assert any("invalid.png" in warning for warning in condition["warnings"])


def test_text_only_call_has_no_invented_window_attachment(tmp_path):
    manifest, cell, _, _ = fixture(tmp_path)
    (cell / "p_repeat_w1.txt").write_text("Retry commentary")
    save(cell / "repeat_w1.json", {"result": "error", "error": "transport failed"})
    save(cell / "repeat_w1.call.json", {"images": [], "status": "error"})
    call = build_dashboard_data(manifest)["conditions"][0]["calls"][0]
    assert call["images"] == [] and call["complete"] is False
