"""Shared acceptance assertions; only validate products emitted by a real runtime."""

import json
import threading
from http.client import HTTPConnection
from pathlib import Path
from urllib.parse import urlencode

import numpy as np

from robouse_rsi.evaluation.records.dataset_paths import collection_directory, dataset_directory
from robouse_rsi.ui.server import DashboardServer


def check_products(
    root, *, method, frames, llm_samples=None, instruction_frames=0, cameras=None, llm_images=True
):
    root = Path(root)
    manifest = json.loads((root / "manifest.json").read_text())
    assert not manifest["recording"].get("finalization_error"), manifest["recording"]
    assert manifest["recording"].get("media_export", {}).get("status") != "error", manifest[
        "recording"
    ]
    assert manifest["recording"]["primary"] == "dual-v1", manifest["recording"]
    data = manifest["datasets"]["episode_000"]
    base = dataset_directory(root)
    assert base != root and not base.is_relative_to(root)
    samples = json.loads((base / "llm/episode_000/samples.json").read_text())
    assert samples and (llm_samples is None or len(samples) == llm_samples)
    for sample in samples:
        assert sample["conversations"][-1]["from"] in {"gpt", "function_call"}
        assert sample["conversations"][-1]["value"]
        assert sample["images"] or not llm_images
        for image in sample["images"]:
            assert (collection_directory(root) / image).is_file(), image
    from lerobot.datasets.lerobot_dataset import LeRobotDataset

    counts, layouts, original = {}, set(), {}
    for product, expected in (("robot", frames), ("robot_instruction", instruction_frames)):
        counts[product] = sum(s["frames"] for s in data[product])
        assert counts[product] == expected, (product, counts, data)
        for segment in data[product]:
            dataset = LeRobotDataset(
                "robouse_rsi/acceptance", root=base / segment["path"], video_backend="pyav"
            )
            assert len(dataset) == segment["frames"]
            camera_keys = tuple(sorted(dataset.meta.video_keys))
            assert camera_keys and (cameras is None or len(camera_keys) == cameras)
            layouts.add(camera_keys)
            for i in (0, len(dataset) - 1):
                record = dataset[i]
                for key in camera_keys:
                    assert record[key].ndim == 3
            for i in range(len(dataset)):
                row = dataset.hf_dataset[i]
                step = int(row["robouse_rsi.control_step"].item())
                if product == "robot":
                    original[step] = row["action"]
                else:
                    np.testing.assert_array_equal(row["action"], original[step])
                    assert dataset[i]["task"] == segment["instruction"]
    assert len(layouts) == 1, layouts
    with DashboardServer(root, port=0) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        client = HTTPConnection("127.0.0.1", server.server_port, timeout=30)

        def get(path, json_body=True):
            client.request("GET", path)
            response = client.getresponse()
            body = response.read()
            assert response.status == 200, (path, response.status, body[:200])
            return json.loads(body) if json_body else body

        try:
            assert get("/", False)
            assert get("/api/runs")
            snapshot = get("/api/events?run=.")
            assert not snapshot["errors"], snapshot["errors"]
            assert snapshot["events"]
            assert all(v.get("status") != "读取异常" for v in snapshot["presentations"].values())
            llm = get("/api/llm?run=.")
            assert not llm["errors"], llm["errors"]
            assert len(llm["items"]) == len(samples), (len(llm["items"]), len(samples))
            assert not llm_images or all(
                item["interaction"]["input_images"] for item in llm["items"]
            )
            checked_images = set()
            for item in llm["items"]:
                for image in item["interaction"]["input_images"]:
                    ref = image["reference"]
                    if ref["sha256"] in checked_images:
                        continue
                    checked_images.add(ref["sha256"])
                    raw = get(
                        "/api/image?"
                        + urlencode(
                            {
                                "run": ".",
                                "path": ref["artifact_ref"],
                                "sha256": ref["sha256"],
                                "encoding": image["encoding"],
                            }
                        ),
                        False,
                    )
                    import io

                    from PIL import Image

                    with Image.open(io.BytesIO(raw)) as decoded:
                        decoded.verify()
            media = get("/api/media?run=.")["files"]
            assert media
            for file in media:
                if file["path"].endswith(".mp4"):
                    assert get("/api/file?" + urlencode({"run": ".", "path": file["path"]}), False)
            for segment in data["robot"]:
                for key in next(iter(layouts)):
                    raw = get(
                        "/api/robot-image?"
                        + urlencode(
                            {"run": ".", "dataset": segment["path"], "frame": 0, "feature": key}
                        ),
                        False,
                    )
                    assert raw.startswith(b"\x89PNG")
        finally:
            client.close()
            server.shutdown()
            thread.join(timeout=5)
    report = {
        "method": method,
        "evidence": "runtime_integration_with_external_test_doubles",
        "run": str(root.resolve()),
        "dataset": str(base),
        "llm_samples": len(samples),
        **counts,
        "camera_keys": list(next(iter(layouts))),
        "ui_http": "passed",
        "lerobot_reader": "passed",
    }
    (root.parent / (root.name + "-acceptance.json")).write_text(json.dumps(report, indent=2))
    return report
