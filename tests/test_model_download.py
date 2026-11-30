"""Range downloads preserve partial files and validate complete model assets."""

import io
import re

import pytest

from robouse_rsi.assets import download_models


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
