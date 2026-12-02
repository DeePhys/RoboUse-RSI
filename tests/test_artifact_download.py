"""Pinned downloads must not silently use proxies or append a full response."""

import hashlib

import pytest

from assets.preparation.manifest import download_manifest
from robouse_rsi.integrations.transport.download import download_file


@pytest.mark.parametrize("range_honored", [True, False])
def test_resume_or_restart_without_environment_proxy(tmp_path, monkeypatch, range_honored):
    body = b"abcdef"
    (tmp_path / "weight.partial").write_bytes(body[:3])

    class Response:
        status_code = 206 if range_honored else 200
        headers = {"Content-Range": "bytes 3-5/6"} if range_honored else {}

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def raise_for_status(self):
            pass

        def iter_content(self, size):
            yield body[3:] if range_honored else body

    class Session:
        trust_env = True

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def get(self, url, **kwargs):
            assert self.trust_env is False
            assert kwargs["headers"] == {"Range": "bytes=3-"}
            return Response()

    monkeypatch.setattr("requests.Session", Session)
    result = download_file(
        "https://example.test/weight",
        tmp_path / "weight",
        size=6,
        sha256=hashlib.sha256(body).hexdigest(),
    )
    assert (tmp_path / "weight").read_bytes() == body
    assert result["cached"] is False
    assert not (tmp_path / "weight.partial").exists()


def test_cached_corruption_is_not_accepted(tmp_path):
    (tmp_path / "weight").write_bytes(b"bad")
    with pytest.raises(ValueError, match="SHA256"):
        download_file("https://example.test/weight", tmp_path / "weight", size=3, sha256="0" * 64)


def test_manifest_escape_rejected_before_network(tmp_path):
    with pytest.raises(ValueError, match="escaping"):
        download_manifest(
            [{"path": "../escape", "url": "https://example.test/file", "size": 1}], tmp_path
        )
