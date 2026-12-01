"""Strict worked-example preparation and real native image attachments."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from PIL import Image

from robouse_rsi.context.assembly.examples import examples_payload
from robouse_rsi.context.selection.supervision_examples import load_supervision_examples

ROOT = Path(__file__).resolve().parents[1]


def write_example(
    bank, *, family="robodojo", task="general_pickup", name="accepted", approved=True
):
    folder = bank / family / task / name
    folder.mkdir(parents=True)
    (folder / "notes.json").write_text(
        json.dumps({"approved": approved, "note_pass": "Approaching"})
    )
    (folder / "raw.json").write_text(json.dumps({"kind": "repair", "run": "source-train-run"}))
    image_path = folder / "frame.png"
    Image.new("RGB", (4, 4), "white").save(image_path)
    (folder / "exemplar.txt").write_text(
        "{NOTE_PASS}\n[[IMAGE:" + image_path.relative_to(bank).as_posix() + "]]\n"
    )
    return folder


def test_native_example_attaches_verified_images_and_preserves_source(tmp_path):
    folder = write_example(tmp_path)
    selected = load_supervision_examples(tmp_path, family="robodojo", task="general_pickup")
    # Rendering operates on loaded memory, never reopens source files or pictures.
    (folder / "exemplar.txt").unlink()
    (folder / "frame.png").unlink()
    result = examples_payload(
        selected, family="robodojo", task="general_pickup", bank=tmp_path, image_offset=3
    )
    assert result["images"] == [str(folder / "frame.png")]
    assert "attachment 4" in result["prompt"]
    assert "[[IMAGE:" not in result["prompt"] and "open it" not in result["prompt"]
    assert "Commentary: Approaching" in result["prompt"]
    assert result["example_ids"] == [str(folder)]
    assert result["examples"][0] == {
        "id": str(folder),
        "source": str(folder),
        "family": "robodojo",
        "task": "general_pickup",
        "kind": "repair",
    }


@pytest.mark.parametrize("family", ["pi05", "cosmos", "robotwin"])
def test_robodojo_never_borrows_examples_from_another_benchmark(tmp_path, family):
    write_example(tmp_path, family=family)
    with pytest.raises(ValueError, match="found 0"):
        load_supervision_examples(tmp_path, family="robodojo", task="general_pickup")


def test_strict_count_never_silently_becomes_zero_or_one_shot(tmp_path):
    write_example(tmp_path, approved=False)
    with pytest.raises(ValueError, match="found 0"):
        load_supervision_examples(tmp_path, family="robodojo", task="general_pickup")
    write_example(tmp_path, name="approved")
    with pytest.raises(ValueError, match="Requested 2.*found 1"):
        load_supervision_examples(tmp_path, family="robodojo", task="general_pickup", count=2)


@pytest.mark.parametrize("problem", ["missing", "corrupt", "no-marker"])
def test_incomplete_example_cannot_be_used_for_one_shot(tmp_path, problem):
    folder = write_example(tmp_path)
    if problem == "missing":
        (folder / "frame.png").unlink()
    elif problem == "corrupt":
        (folder / "frame.png").write_bytes(b"not an image")
    else:
        (folder / "exemplar.txt").write_text("Only text, no visual evidence")
    with pytest.raises(ValueError, match="image"):
        load_supervision_examples(tmp_path, family="robodojo", task="general_pickup")


def test_absolute_markers_and_duplicate_attachments_keep_stable_numbers(tmp_path):
    folder = write_example(tmp_path)
    (folder / "exemplar.txt").write_text(
        f"[[IMAGE:{folder}/frame.png]]\n[[IMAGE:{folder}/frame.png]]"
    )
    selected = load_supervision_examples(tmp_path, family="robodojo", task="general_pickup")
    result = examples_payload(selected, family="robodojo", task="general_pickup", bank=tmp_path)
    assert result["images"] == [str(folder / "frame.png")]
    assert result["prompt"].count("attachment 1") == 2


def test_example_image_budget_drops_optional_frames_and_rejects_core_overflow(tmp_path):
    folder = write_example(tmp_path)
    for name in ("optional.png", "second.png"):
        Image.new("RGB", (4, 4), "black").save(folder / name)
    (folder / "exemplar.txt").write_text(
        f"[Context] The first window\n[[IMAGE:{folder}/optional.png]]\n"
        f"[Example, stage 1]\n[[IMAGE:{folder}/frame.png]]\n"
        f"[Example, stage 2]\n[[IMAGE:{folder}/second.png]]\n"
    )
    selected = load_supervision_examples(tmp_path, family="robodojo", task="general_pickup")
    result = examples_payload(
        selected, family="robodojo", task="general_pickup", bank=tmp_path, max_images=2
    )
    assert result["images"] == [str(folder / "frame.png"), str(folder / "second.png")]
    with pytest.raises(ValueError, match="core images"):
        examples_payload(
            selected, family="robodojo", task="general_pickup", bank=tmp_path, max_images=1
        )


def test_zero_shot_does_not_require_bank_and_malformed_notes_cannot_be_selected(tmp_path):
    assert (
        load_supervision_examples(
            tmp_path / "absent", family="robodojo", task="general_pickup", count=0
        )
        == ()
    )
    folder = write_example(tmp_path)
    (folder / "notes.json").write_text("[]")
    with pytest.raises(ValueError, match="found 0"):
        load_supervision_examples(tmp_path, family="robodojo", task="general_pickup")


def test_generic_fewshot_cli_strict_mode_fails_for_empty_task_bank(tmp_path):
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "robouse_rsi",
            "memory",
            "fewshot",
            "--strict",
            "--family",
            "robotwin",
            "--task",
            "handover_block",
            "--n",
            "1",
        ],
        cwd=ROOT,
        env=dict(os.environ, FEWSHOT_BANK=str(tmp_path)),
        capture_output=True,
        text=True,
    )
    assert result.returncode != 0
    assert result.stdout == "" and "refusing to run with fewer examples" in result.stderr


def test_generic_fewshot_cli_strict_mode_preserves_legacy_marker_protocol(tmp_path):
    folder = write_example(tmp_path, family="robotwin", task="handover_block")
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "robouse_rsi",
            "memory",
            "fewshot",
            "--strict",
            "--family",
            "robotwin",
            "--task",
            "handover_block",
            "--n",
            "1",
        ],
        cwd=ROOT,
        env=dict(os.environ, FEWSHOT_BANK=str(tmp_path)),
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr
    assert f"[[IMAGE:{folder}/frame.png]]" in result.stdout


def test_strict_driver_preflight_cannot_override_missing_bank(tmp_path):
    result = subprocess.run(
        ["bash", str(ROOT / "robouse_rsi/orchestration/supervision/driver.sh"), "0"],
        cwd=ROOT,
        env=dict(
            os.environ,
            JUDGE_REPO_ROOT=str(ROOT),
            FAMILY_OVERRIDE="pi05",
            ENGINE="qwen",
            ROBOUSE_RSI_SUPERVISION_PREFLIGHT="1",
            FEWSHOT="1",
            FEWSHOT_STRICT="1",
            FEWSHOT_ALLOW_MISSING="1",
            FEWSHOT_BANK=str(tmp_path / "absent"),
        ),
        capture_output=True,
        text=True,
    )
    assert result.returncode == 4
    assert "missing 1-shot example bank" in result.stderr
