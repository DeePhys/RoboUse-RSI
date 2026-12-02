"""History loading stays bounded and HTTP compression preserves saved evidence."""

import gzip
import json
from urllib.parse import urlencode

import pytest
from test_live_ui import make_legacy, request
from test_live_ui import recording as recording
from test_live_ui import server as server


@pytest.mark.parametrize(
    "encoding,compressed",
    [
        ("identity", False),
        ("gzip", True),
        ("gzip;q=0.5", True),
        ("*;q=1", True),
        ("gzip;q=0,*;q=1", False),
        ("gzip;q=0", False),
        ("gzip;q=invalid", False),
    ],
)
def test_json_compression_preserves_response_and_respects_negotiation(
    server, recording, encoding, compressed
):
    episode = recording.episode()
    episode.event("runtime", "test.record", data={"text": "同步回放 " * 1000})
    path = "/api/events?run=run"
    status, _, original = request(server, path)
    assert status == 200
    status, headers, body = request(server, path, headers={"Accept-Encoding": encoding})
    assert status == 200
    assert headers["Vary"] == "Accept-Encoding"
    assert int(headers["Content-Length"]) == len(body)
    assert (headers.get("Content-Encoding") == "gzip") is compressed
    if compressed:
        assert len(body) < len(original) / 2
        body = gzip.decompress(body)
    assert json.loads(body) == json.loads(original)


def test_small_json_does_not_pay_compression_overhead(server):
    status, headers, body = request(server, "/api/experiments", headers={"Accept-Encoding": "gzip"})
    assert status == 200 and json.loads(body) is None
    assert "Content-Encoding" not in headers
    assert int(headers["Content-Length"]) == len(body)


@pytest.mark.parametrize("legacy", [False, True])
def test_history_batches_reduce_requests_without_losing_events(server, recording, legacy):
    if legacy:
        make_legacy(recording)
    episode = recording.episode()
    for index in range(705):
        episode.event("benchmark", "observation.received", data={"record": {"step": index}})

    def load(history):
        cursor = None
        rows = []
        pages = []
        while True:
            params = {"run": "run"}
            if cursor:
                params["cursor"] = cursor
                if history:
                    params["batch"] = "history"
            status, _, body = request(server, "/api/events?" + urlencode(params))
            assert status == 200
            data = json.loads(body)
            rows.extend(data["events"])
            pages.append(len(data["events"]))
            assert len(data["events"]) <= 600
            if not data["more"]:
                return rows, pages
            cursor = data["cursor"]
            assert len(pages) < 20

    original, slow = load(False)
    history, fast = load(True)
    assert history == original
    assert len(history) == len({row["event_id"] for row in history}) == 706
    assert fast[0] == slow[0] and len(fast) < len(slow)
    assert [
        row["data"]["record"]["step"] for row in history if row["category"] == "benchmark"
    ] == list(range(705))


def test_history_batches_still_respect_byte_budget(server, recording, monkeypatch):
    monkeypatch.setattr("robouse_rsi.evaluation.records.live.MAX_BATCH_BYTES", 4096)
    episode = recording.episode()
    for index in range(20):
        episode.event("runtime", "test.record", data={"index": index, "text": "x" * 500})
    cursor, observed = None, []
    while True:
        params = {"run": "run", "batch": "history"}
        if cursor:
            params["cursor"] = cursor
        status, _, body = request(server, "/api/events?" + urlencode(params))
        assert status == 200
        data = json.loads(body)
        assert (
            sum(len(json.dumps(row, ensure_ascii=False).encode()) for row in data["events"]) <= 4096
        )
        observed.extend(
            row["data"]["index"] for row in data["events"] if row["event"] == "test.record"
        )
        if not data["more"]:
            break
        cursor = data["cursor"]
    assert observed == list(range(20))
