import io
import re

import pytest

from assets.preparation import download_models


def test_file_download_resumes_each_range_and_skips_verified_assets(tmp_path, monkeypatch):
    monkeypatch.setattr(download_models, "CHUNK", 8)
    payload = b"0123456789abcdefghij"
    item = {"rfilename": "weights/model.bin", "size": len(payload)}
    parts = tmp_path / ".download-parts/weights/model.bin"
    parts.mkdir(parents=True)
    (parts / "0.incomplete").write_bytes(payload[:3])
    requests = []

    def request(url, headers):
        first, last = map(int, re.fullmatch(r"bytes=(\d+)-(\d+)", headers["Range"]).groups())
        requests.append((first, last))
        response = io.BytesIO(payload[first : last + 1])
        response.status = 206
        response.headers = {"Content-Range": f"bytes {first}-{last}/{len(payload)}"}
        return response

    def verify(path, manifest_item):
        return path.is_file() and path.read_bytes() == payload

    download_models._download_file(
        request, verify, tmp_path, "owner/model", "revision", "model", item, 2
    )
    assert (tmp_path / item["rfilename"]).read_bytes() == payload
    assert sorted(requests) == [(3, 7), (8, 15), (16, 19)]
    assert not parts.exists()
    requests.clear()
    download_models._download_file(
        request, verify, tmp_path, "owner/model", "revision", "model", item, 2
    )
    assert requests == []


def test_file_download_preserves_an_existing_mismatched_asset(tmp_path):
    path = tmp_path / "weights.bin"
    path.write_bytes(b"existing")

    def unexpected_request(*args):
        pytest.fail("A mismatched destination must be reviewed before downloading")

    with pytest.raises(RuntimeError, match="does not match"):
        download_models._download_file(
            unexpected_request,
            lambda *args: False,
            tmp_path,
            "owner/model",
            "revision",
            "model",
            {"rfilename": "weights.bin", "size": 20},
            2,
        )
    assert path.read_bytes() == b"existing"


@pytest.mark.parametrize("filename", ["../outside.bin", "/outside.bin"])
def test_file_download_rejects_unsafe_paths_before_side_effects(tmp_path, filename):
    def unexpected_call(*args):
        pytest.fail("Unsafe paths must be rejected before verification or downloading")

    with pytest.raises(ValueError, match="Unsafe remote filename"):
        download_models._download_file(
            unexpected_call,
            unexpected_call,
            tmp_path,
            "owner/model",
            "revision",
            "model",
            {"rfilename": filename, "size": 4},
            1,
        )
    assert list(tmp_path.iterdir()) == []


def test_file_download_retains_parts_when_final_verification_fails(tmp_path):
    payload = b"corrupted"

    with pytest.raises(RuntimeError, match="Hash mismatch"):
        download_models._download_file(
            lambda *args: io.BytesIO(payload),
            lambda *args: False,
            tmp_path,
            "owner/model",
            "revision",
            "model",
            {"rfilename": "weights.bin", "size": len(payload)},
            1,
        )

    assert not (tmp_path / "weights.bin").exists()
    assert (tmp_path / "weights.bin.assembling").read_bytes() == payload
    assert (tmp_path / ".download-parts/weights.bin/0").read_bytes() == payload


def test_file_download_retries_interrupted_response_from_saved_offset(tmp_path, monkeypatch):
    monkeypatch.setattr(download_models.time, "sleep", lambda seconds: None)
    payload = b"abcdefgh"
    requests = []

    def request(url, headers):
        requests.append(headers)
        if len(requests) == 1:
            return io.BytesIO(payload[:3])
        response = io.BytesIO(payload[3:])
        response.status = 206
        response.headers = {"Content-Range": "bytes 3-7/8"}
        return response

    download_models._download_file(
        request,
        lambda path, file_info: path.is_file() and path.read_bytes() == payload,
        tmp_path,
        "owner/model",
        "revision",
        "model",
        {"rfilename": "weights.bin", "size": len(payload)},
        1,
    )

    assert requests == [{}, {"Range": "bytes=3-7"}]
    assert (tmp_path / "weights.bin").read_bytes() == payload
    assert not (tmp_path / ".download-parts/weights.bin").exists()


@pytest.mark.parametrize("adapter", ["pi05_rlinf", "pi05_libero_rlinf"])
def test_rlinf_preflight_accepts_checkpoint_with_bundled_config(tmp_path, adapter):
    from robouse_rsi.integrations.models.preflight import preflight_model

    weights = tmp_path / "model.safetensors"
    tokenizer = tmp_path / "tokenizer.model"
    settings = {"weights": str(tmp_path), "tokenizer": str(tokenizer)}
    with pytest.raises(FileNotFoundError, match="model.safetensors"):
        preflight_model(adapter, settings)
    weights.touch()
    with pytest.raises(FileNotFoundError, match="tokenizer.model"):
        preflight_model(adapter, settings)
    tokenizer.touch()
    preflight_model(adapter, settings)
    with pytest.raises(FileNotFoundError, match="config.json"):
        preflight_model("pi05", settings)
