"""Attachment organization preserves executable evidence and can be rolled back."""

import hashlib
import json
from pathlib import Path

import numpy as np
import pytest

from robouse_rsi.evaluation.records.experiments import resolve_artifact
from robouse_rsi.runtime.recording import ExperimentRecorder
from robouse_rsi.runtime.recording.artifact_migration import organize_artifacts


def test_new_artifacts_are_readable_typed_and_exact_text_is_recoverable(tmp_path):
    recorder = ExperimentRecorder(tmp_path / "run")
    original = '{"answer":' + json.dumps("中文 " * 100, ensure_ascii=False) + ', "values":[1,2]}'
    ref = recorder.blob(
        {
            "reply": original,
            "image": np.zeros((2, 3, 3), np.uint8),
            "depth": np.zeros((2, 3), np.float32),
        }
    )
    data = ref
    assert not (recorder.root / "artifacts/json").exists()
    assert data["image"]["artifact_ref"].startswith("artifacts/images/")
    assert data["depth"]["artifact_ref"].startswith("artifacts/arrays/")
    reply = data["reply"]
    assert reply == original
    assert not (recorder.root / "artifacts/text").exists()
    assert resolve_artifact(recorder.root, ref)["reply"] == original
    assert recorder.encode(original) == reply
    # Invalid / ambiguous JSON is retained as plain text, not silently normalized.
    duplicate = '{"x":1,"x":2,"text":' + json.dumps("a" * 300) + "}"
    duplicate_ref = recorder.encode(duplicate)
    assert duplicate_ref == duplicate
    assert resolve_artifact(recorder.root, duplicate_ref) == duplicate


@pytest.fixture
def legacy(tmp_path):
    root = tmp_path / "old"
    (root / "artifacts").mkdir(parents=True)

    def blob(raw, suffix, **extra):
        digest = hashlib.sha256(raw).hexdigest()
        relative = "artifacts/" + digest + suffix
        (root / relative).write_bytes(raw)
        return {"artifact_ref": relative, "sha256": digest, **extra}

    original = '{"answer": [1,2],"text":"' + "hello " * 60 + '"}'
    text = blob(original.encode(), ".txt", encoding="text")
    nested = blob(json.dumps({"message": text}).encode(), ".json", encoding="json")
    (root / "manifest.json").write_text(
        json.dumps(
            {
                "schema_version": "1.0",
                "run_id": "example",
                "recording": {"mode": "standard"},
                "episodes": ["episode_000"],
                "metadata": {"test": nested},
            }
        )
    )
    (root / "result.json").write_text(
        '{"execution":{"status":"completed"},"task":{"success":true}}'
    )
    logs = root / "episodes/episode_000"
    logs.mkdir(parents=True)
    (logs / "llm.jsonl").write_text(
        json.dumps({"event_id": "evt_1", "sequence": 1, "data": {"output_ref": nested}}) + "\n"
    )
    return root, original, nested


def test_migration_rewrites_nested_digests_backs_up_and_is_idempotent(legacy):
    root, original, old_ref = legacy
    original_files = {p.relative_to(root): p.read_bytes() for p in root.rglob("*") if p.is_file()}
    report = organize_artifacts(root)
    assert report["changed"] and report["formatted_json_texts"] == 1
    backup = Path(report["backup"])
    assert all((backup / name).read_bytes() == raw for name, raw in original_files.items())
    assert resolve_artifact(backup, old_ref) == {"message": original}
    row = json.loads((root / "episodes/episode_000/llm.jsonl").read_text())
    ref = row["data"]["output_ref"]
    assert row["event_id"] == "evt_1" and row["sequence"] == 1
    assert resolve_artifact(root, ref) == {"message": original}
    assert ref == json.loads((root / "manifest.json").read_text())["metadata"]["test"]
    assert not list((root / "artifacts").glob("*.*"))
    for path in (root / "artifacts").rglob("*"):
        if path.is_file():
            index = json.loads((root / ".artifact-index.json").read_text())
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            group = path.parent.relative_to(root / "artifacts").as_posix()
            assert (
                index["files"][f"{group}/{digest}{path.suffix}"]
                == path.relative_to(root).as_posix()
            )
            if path.suffix == ".json":
                assert '\n  "' in path.read_text()
    assert organize_artifacts(root)["changed"] is False


@pytest.mark.parametrize("problem", ["running", "bad_digest", "symlink"])
def test_migration_refuses_unsafe_inputs_without_modifying_records(legacy, problem):
    root, _, ref = legacy
    if problem == "running":
        (root / "result.json").write_text('{"execution":{"status":"running"}}')
    elif problem == "bad_digest":
        (root / ref["artifact_ref"]).write_text("{}")
    else:
        (root / "artifacts/link.txt").symlink_to(root / "result.json")
    original = {p.relative_to(root): p.read_bytes() for p in root.rglob("*") if p.is_file()}
    with pytest.raises(ValueError):
        organize_artifacts(root)
    assert all((root / name).read_bytes() == raw for name, raw in original.items())
    assert not (root.parent / ".artifact-backups").exists()


def test_jsonl_protocol_text_is_inline_and_exact_without_another_copy(tmp_path):
    recorder = ExperimentRecorder(tmp_path / "run")
    original = json.dumps({"step": 0, "notes": "x" * 300}) + "\n" + '{"step": 10}' + "\n"
    ref = recorder.encode(original)
    assert ref == original
    assert not (recorder.root / "artifacts/json").exists()
    assert resolve_artifact(recorder.root, ref) == original


@pytest.mark.parametrize(
    "image_format,suffix", [("PNG", ".png"), ("JPEG", ".jpg"), ("WEBP", ".webp")]
)
def test_base64_images_are_saved_as_rasters_and_restore_exact_transport(
    tmp_path, image_format, suffix
):
    import base64
    import io

    from PIL import Image

    from robouse_rsi.runtime.recording.artifact_format import decode_base64_image
    from robouse_rsi.ui.views.presentation import EventPresentation

    stream = io.BytesIO()
    Image.new("RGB", (4, 3), (32, 64, 128)).save(stream, format=image_format)
    raw = stream.getvalue()
    encoded = base64.b64encode(raw).decode("ascii")
    recorder = ExperimentRecorder(tmp_path / "run")
    message = {"type": "image", "mimeType": "image/" + image_format.lower(), "data": encoded}
    ref = recorder.blob(message)
    stored = ref
    image = stored["data"]
    assert image["encoding"] == "base64"
    assert image["artifact_ref"].startswith("artifacts/images/") and image["artifact_ref"].endswith(
        suffix
    )
    assert (recorder.root / image["artifact_ref"]).read_bytes() == raw
    assert resolve_artifact(recorder.root, ref) == message
    assert EventPresentation(recorder.root).images(stored)[0]["encoding"] == "raster"
    assert recorder.encode(encoded) == image
    assert decode_base64_image(encoded + "\n") is None
    assert decode_base64_image(base64.b64encode(b"ordinary text")) is None
    assert decode_base64_image("/9j/%%%invalid") is None
    assert decode_base64_image("普通文本") is None


def test_migration_fixes_base64_text_in_typed_layout_with_nested_references(tmp_path):
    import base64
    import io

    from PIL import Image

    recorder = ExperimentRecorder(tmp_path / "run")
    stream = io.BytesIO()
    Image.new("RGB", (5, 4), (100, 20, 30)).save(stream, format="JPEG")
    raw = stream.getvalue()
    encoded = base64.b64encode(raw).decode("ascii")
    # Reproduce the pre-fix shape, including its already-organized layout marker.
    old_ref = {**recorder.bytes(encoded.encode(), ".txt"), "encoding": "text"}
    message = {"type": "image", "data": old_ref, "mimeType": "image/jpeg"}
    episode = recorder.episode()
    episode.event("llm", "response.received", data={"body": recorder.blob(message)})
    episode.finish("completed")
    recorder.finish("completed")
    from robouse_rsi.evaluation.records.experiments import events

    before = events(recorder.root, resolve=True)
    report = organize_artifacts(recorder.root)
    assert report["decoded_base64_images"] == 1
    assert events(recorder.root, resolve=True) == before
    assert not (recorder.root / old_ref["artifact_ref"]).exists()
    assert (Path(report["backup"]) / old_ref["artifact_ref"]).read_text() == encoded
    image = next((recorder.root / "artifacts/images").glob("*.jpg"))
    assert image.read_bytes() == raw
    assert organize_artifacts(recorder.root)["changed"] is False
