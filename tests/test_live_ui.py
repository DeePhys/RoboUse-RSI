import base64
import io
import json
import threading
from http.client import HTTPConnection
from types import SimpleNamespace
from urllib.parse import urlencode

import pytest

from robouse_rsi.evaluation.records.live import LiveExperiments
from robouse_rsi.runtime.recording import ExperimentRecorder
from robouse_rsi.ui.server import DashboardServer


@pytest.fixture
def recording(tmp_path):
    recorder = ExperimentRecorder(tmp_path / "run", {"task": "ui_test"})
    yield recorder
    recorder.close()


def make_legacy(recording):
    # Explicit fixture for partial/truncated JSONL compatibility, not new storage.
    recording.manifest["recording"].pop("storage", None)
    (recording.root / "manifest.json").write_text(json.dumps(recording.manifest))


def test_live_reads_partial_lines_and_late_category_without_missing_events(recording):
    make_legacy(recording)
    episode = recording.episode("attempt_0")
    store = LiveExperiments(recording.root.parent)
    first = store.snapshot("run")
    assert first["counts"]["runtime"] == 1
    episode.event("llm", "response.received", role="planner", data={"text": "你好"})
    path = episode.directory / "llm.jsonl"
    complete = path.read_bytes()
    path.write_bytes(complete[:-4])  # A UTF-8 code point / JSON may be partly written.
    partial = store.snapshot("run", cursor=first["cursor"])
    assert partial["events"] == []
    path.write_bytes(complete)
    episode.event("benchmark", "step", data={"step": 1})
    second = store.snapshot("run", cursor=partial["cursor"])
    assert [e["category"] for e in second["events"]] == ["llm", "benchmark"]
    assert second["events"][0]["data"]["text"] == "你好"
    assert store.snapshot("run", cursor=second["cursor"])["events"] == []
    # Independent file cursors retain even a lower-sequence append in another stream.
    row = second["events"][0].copy()
    row.update(sequence=1, category="policy")
    (episode.directory / "policy.jsonl").write_text(json.dumps(row) + "\n")
    assert store.snapshot("run", cursor=second["cursor"])["events"][0]["category"] == "policy"


def test_pagination_rotation_and_new_episode(recording):
    make_legacy(recording)
    episode = recording.episode("a")
    for index in range(7):
        episode.event("policy", "predict", data={"index": index})
    store = LiveExperiments(recording.root)
    cursor, seen = None, []
    for _ in range(10):
        page = store.snapshot(".", cursor=cursor, limit=2)
        seen.extend(page["events"])
        cursor = page["cursor"]
        if not page["more"]:
            break
    assert len(seen) == 8 and len({r["event_id"] for r in seen}) == 8
    path = episode.directory / "policy.jsonl"
    path.rename(path.with_suffix(".old"))
    episode.event("policy", "predict", data={"index": 8})
    rotated = store.snapshot(".", cursor=cursor)
    assert rotated["resets"] == [{"episode_id": "a", "category": "policy"}]
    assert rotated["counts"]["policy"] == 1
    recording.episode("b").event("llm", "new_episode")
    page = store.snapshot(".", cursor=rotated["cursor"])
    assert {e["episode_id"] for e in page["events"]} == {"b"}
    assert all(e["episode_id"] == "a" for e in store.snapshot(".", episode="a")["events"])
    with pytest.raises(ValueError, match="Unknown episode"):
        store.snapshot(".", episode="../secret")


def test_malformed_complete_line_is_reported_not_confused_with_partial(recording):
    make_legacy(recording)
    episode = recording.episode()
    path = episode.directory / "llm.jsonl"
    path.write_text("invalid json\n")
    episode.event("llm", "good")
    assert not (episode.directory / "llm.formatted.json").exists()
    page = LiveExperiments(recording.root).snapshot(".")
    assert len(page["errors"]) == 1
    assert any(e["event"] == "good" for e in page["events"])


def test_discovery_and_attachment_boundaries(recording, tmp_path):
    store = LiveExperiments(tmp_path)
    assert [r["key"] for r in store.discover()["runs"]] == ["run"]
    secret = tmp_path / "secret.txt"
    secret.write_text("private")
    ref = recording.bytes(b"hello", ".txt")
    assert store.attachment("run", ref["artifact_ref"]).is_file()
    (recording.root / "artifacts" / "outside.txt").symlink_to(secret)
    (recording.root / "artifacts" / "inside.json").symlink_to(recording.root / "result.json")
    for name in [
        "../secret.txt",
        "config.yaml",
        "artifacts/../../secret.txt",
        "artifacts/outside.txt",
        "artifacts/inside.json",
        "artifacts/../result.json",
    ]:
        with pytest.raises(ValueError):
            store.attachment("run", name)
    with pytest.raises(ValueError):
        store.run("../")
    with pytest.raises(ValueError):
        store.snapshot("run", cursor="not a cursor")
    malformed = base64.urlsafe_b64encode(
        json.dumps({"episodes/episode_000/runtime.jsonl": 1}).encode()
    ).decode()
    recording.episode()
    with pytest.raises(ValueError, match="cursor"):
        store.snapshot("run", cursor=malformed)


@pytest.fixture
def server(recording):
    with DashboardServer(recording.root.parent, port=0) as http:
        thread = threading.Thread(target=http.serve_forever, daemon=True)
        thread.start()
        yield http
        http.shutdown()
        thread.join(timeout=5)


def request(server, path, *, method="GET", headers=None):
    connection = HTTPConnection("127.0.0.1", server.server_port, timeout=5)
    connection.request(method, path, headers=headers or {})
    response = connection.getresponse()
    result = response.status, dict(response.getheaders()), response.read()
    connection.close()
    return result


def test_http_live_calls_artifacts_and_static_assets(server, recording):
    for path in ("/", "/app.js", "/style.css", "/records.js", "/live.js"):
        status, headers, body = request(server, path)
        assert status == 200 and body
        assert "frame-ancestors 'none'" in headers["Content-Security-Policy"]
    episode = recording.episode()
    before = json.loads(request(server, "/api/events?run=run")[2])
    episode.call(
        "llm", "generate", lambda: {"answer": "move_to"}, {"messages": ["真实输入"]}, role="planner"
    )
    data = json.loads(
        request(server, "/api/events?" + urlencode({"run": "run", "cursor": before["cursor"]}))[2]
    )
    assert [e["event"] for e in data["events"]] == ["call.started", "call.completed"]
    ref = data["events"][0]["data"]["input_ref"]
    assert ref == {"messages": ["真实输入"]}
    grouped = json.loads(request(server, "/api/llm?run=run")[2])
    assert grouped["items"][0]["interaction"]["input"] == ref
    assert grouped["items"][0]["interaction"]["output"] == {"answer": "move_to"}
    assert data["result"]["execution"]["status"] == "running"
    assert data["result"]["task"]["success"] is None
    episode.finish("completed", verdict={"success": True})
    recording.finish("completed")
    assert (
        json.loads(request(server, "/api/events?run=run")[2])["result"]["task"]["success"] is True
    )


def test_http_is_read_only_local_and_supports_video_seeking(server, recording):
    assert request(server, "/api/runs", headers={"Host": "attacker.invalid"})[0] == 403
    assert request(server, "/api/runs", method="POST")[0] == 405
    assert request(server, "/api/file?run=run&path=config.yaml")[0] == 400
    assert request(server, "/api/file?run=run&path=artifacts/missing.png")[0] == 404
    media = recording.root / "media" / "episode"
    media.mkdir(parents=True)
    (media / "test.mp4").write_bytes(b"0123456789")
    url = "/api/file?" + urlencode({"run": "run", "path": "media/episode/test.mp4"})
    status, headers, body = request(server, url, headers={"Range": "bytes=2-5"})
    assert status == 206 and body == b"2345"
    assert headers["Content-Range"] == "bytes 2-5/10"
    assert request(server, url, headers={"Range": "bytes=-3"})[2] == b"789"
    assert request(server, url, headers={"Range": "bytes=11-15"})[0] == 416
    assert (
        json.loads(request(server, "/api/media?run=run")[2])["files"][0]["path"]
        == "media/episode/test.mp4"
    )


def test_bounded_pages_across_categories_and_episodes(recording, monkeypatch):
    monkeypatch.setattr("robouse_rsi.evaluation.records.live.MAX_BATCH_EVENTS", 3)
    for name in ("a", "b"):
        episode = recording.episode(name)
        for category in ("llm", "policy", "benchmark", "runtime"):
            episode.event(category, "tick")
    reader = LiveExperiments(recording.root)
    cursor, identifiers = None, []
    for _ in range(10):
        page = reader.snapshot(".", cursor=cursor)
        assert len(page["events"]) <= 3
        identifiers.extend(row["event_id"] for row in page["events"])
        cursor = page["cursor"]
        if not page["more"]:
            break
    assert len(identifiers) == len(set(identifiers)) == 10
    assert sum(page["counts"].values()) == 10


def test_human_titles_preserve_tool_request_feedback_and_reset_meaning(recording):
    from robouse_rsi.ui.views.presentation import EventPresentation

    presenter = EventPresentation(recording.root)

    def describe(category, event, **data):
        return presenter.describe({"category": category, "event": event, "data": data})

    request_view = describe(
        "llm",
        "call.completed",
        operation="next",
        output_ref=recording.blob({"kind": "call", "name": "pi0_pick"}),
    )
    assert request_view["title"] == "Tool request · VLA grasp"
    assert "subsequent tool feedback" in request_view["summary"]
    feedback = describe(
        "llm",
        "sdk.event",
        payload={
            "item": {"type": "mcpToolCall", "tool": "pi0_pick", "result": {"task_success": True}}
        },
    )
    assert feedback["title"] == "Tool feedback · VLA grasp"
    assert feedback["content"]["result"]["task_success"] is True
    assert (
        describe(
            "llm", "sdk.event", payload={"item": {"type": "agentMessage", "text": "需要抓取剪刀"}}
        )["title"]
        == "Model notes"
    )
    assert (
        describe("llm", "sdk.event", method="thread/tokenUsage/updated")["title"]
        == "Model token usage updated"
    )
    ended = describe(
        "llm", "sdk.event", method="turn/completed", payload={"turn": {"status": "interrupted"}}
    )
    assert ended["status"] == "Interrupted"
    assert describe("policy", "call.started", operation="reset")["title"] == "Policy state reset"
    assert (
        describe("benchmark", "call.started", operation="reset")["title"]
        == "Reset simulation scene"
    )


def test_image_preview_references_verified_rasters_and_sdk_base64(server, recording):
    from robouse_rsi.ui.views.presentation import EventPresentation

    # A complete tiny PNG, used both as a canonical camera frame and SDK tool image.
    png = base64.b64decode(
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jRZkAAAAASUVORK5CYII="
    )
    raster = recording.bytes(png, ".png")
    encoded = recording.bytes(base64.b64encode(png), ".txt")
    episode = recording.episode()
    episode.call("benchmark", "observe", lambda: {"step": 25, "images": {"overview": raster}}, {})
    response = json.loads(request(server, "/api/events?run=run")[2])
    event = next(e for e in response["events"] if e["event"] == "call.completed")
    view = response["presentations"][event["event_id"]]
    assert view["observation"] and view["step"] == 25
    assert view["images"][0]["reference"]["sha256"] == raster["sha256"]
    assert "title" not in event and event["data"]["operation"] == "observe"
    sdk_images = EventPresentation(recording.root).images(
        {"result": {"content": [{"type": "image", "data": encoded, "mimeType": "image/png"}]}}
    )
    assert sdk_images[0]["encoding"] == "base64"
    for ref, encoding in [(raster, "raster"), (encoded, "base64")]:
        params = {
            "run": "run",
            "path": ref["artifact_ref"],
            "sha256": ref["sha256"],
            "encoding": encoding,
        }
        status, headers, body = request(server, "/api/image?" + urlencode(params))
        assert status == 200 and body == png and headers["Content-Type"] == "image/png"
        params["sha256"] = "0" * 64
        assert request(server, "/api/image?" + urlencode(params))[0] == 400
    bad = recording.bytes(b"<svg/>", ".svg")
    assert (
        request(
            server,
            "/api/image?"
            + urlencode({"run": "run", "path": bad["artifact_ref"], "sha256": bad["sha256"]}),
        )[0]
        == 400
    )
    assert request(server, "/api/image?run=run&path=../private.png")[0] == 400


def test_http_llm_pairs_calls_and_returns_unchanged_cursor(server, recording):
    episode = recording.episode()
    episode.call("llm", "generate", lambda: {"text": "done"}, {"prompt": "task"}, role="planner")
    status, _, body = request(server, "/api/llm?run=run")
    assert status == 200
    snapshot = json.loads(body)
    assert len(snapshot["items"]) == 1
    view = snapshot["items"][0]["interaction"]
    assert view["input"] == {"prompt": "task"} and view["output"] == {"text": "done"}
    assert view["status"] == "Returned" and view["usage"] is None
    next_page = json.loads(
        request(server, "/api/llm?" + urlencode({"run": "run", "cursor": snapshot["cursor"]}))[2]
    )
    assert next_page["unchanged"]
    assert request(server, "/api/llm?run=run&episode=missing")[0] == 400


def test_sdk_raster_reference_loads_without_double_base64_decoding(server, recording):
    from PIL import Image

    from robouse_rsi.ui.views.presentation import EventPresentation

    stream = io.BytesIO()
    Image.new("RGB", (3, 4), (50, 10, 70)).save(stream, format="JPEG")
    raw = stream.getvalue()
    content = recording.encode(
        {"type": "image", "mimeType": "image/jpeg", "data": base64.b64encode(raw).decode()}
    )
    image = EventPresentation(recording.root).images(content)[0]
    ref = image["reference"]
    status, headers, body = request(
        server,
        "/api/image?"
        + urlencode(
            {
                "run": "run",
                "path": ref["artifact_ref"],
                "sha256": ref["sha256"],
                "encoding": image["encoding"],
            }
        ),
    )
    assert status == 200 and headers["Content-Type"] == "image/jpeg" and body == raw


def test_icl_observations_use_recorded_step_not_unlabelled_rpc(recording):
    from robouse_rsi.ui.views.presentation import EventPresentation

    episode = recording.episode()
    image = recording.bytes(
        base64.b64decode(
            "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jRZkAAAAASUVORK5CYII="
        ),
        ".png",
    )
    episode.call("benchmark", "observe", lambda: {"vision": {"cam_head": image}}, {})
    episode.event(
        "benchmark",
        "observation.received",
        data={"record": {"step": 10, "images": {"cam_head": image}}},
    )
    rows = LiveExperiments(recording.root).snapshot(".")["events"]
    presenter = EventPresentation(recording.root)
    rpc = next(r for r in rows if r["event"] == "call.completed")
    observation = next(r for r in rows if r["event"] == "observation.received")
    assert not presenter.describe(rpc)["observation"]
    view = presenter.describe(observation)
    assert view["observation"] and view["step"] == 10 and len(view["images"]) == 1


def test_live_robot_transition_shows_only_post_action_observation(recording):
    from robouse_rsi.ui.views.presentation import EventPresentation

    episode = recording.episode()
    before = recording.bytes(b"before", ".png")
    after = recording.bytes(b"after", ".png")
    episode.event(
        "benchmark",
        "robot.transition",
        data={
            "observation": {"step": 9, "images": {"head": before}},
            "action": [0.25],
            "next_observation": {"step": 10, "images": {"head": after}},
        },
    )
    rows = LiveExperiments(recording.root).snapshot(".")["events"]
    transition = next(row for row in rows if row["event"] == "robot.transition")
    view = EventPresentation(recording.root).describe(transition)
    assert view["observation"] and view["step"] == 10
    assert len(view["images"]) == 1
    assert view["images"][0]["reference"]["artifact_ref"] == after["artifact_ref"]
    assert [v["step"] for v in view["observations"]] == [9, 10]
    assert [v["phase"] for v in view["observations"]] == ["before", "after"]
    assert view["observations"][0]["images"][0]["reference"] == before


def test_memory_events_keep_their_recorded_observation_phases(recording):
    from robouse_rsi.ui.views.presentation import EventPresentation

    episode = recording.episode()
    before = {"step": 9, "images": {"head": recording.bytes(b"before", ".png")}}
    after = {"step": 10, "images": {"head": recording.bytes(b"after", ".png")}}
    episode.event("runtime", "memory.selected", data={"observation": before})
    episode.event(
        "runtime", "memory.appended", data={"interaction": {"before": before, "after": after}}
    )
    presenter = EventPresentation(recording.root)
    events = LiveExperiments(recording.root).snapshot(".")["events"]
    frames = {
        row["event"]: [(f["phase"], f["step"]) for f in presenter.describe(row)["observations"]]
        for row in events
        if row["event"] in {"memory.selected", "memory.appended"}
    }
    assert frames == {
        "memory.selected": [("current", 9)],
        "memory.appended": [("before", 9), ("after", 10)],
    }


def test_cell_projection_preserves_exception_and_unknown_image_count(recording):
    from robouse_rsi.ui.views.presentation import EventPresentation

    episode = recording.episode()
    episode.event(
        "runtime",
        "code_policy.cell",
        data={
            "number": 1,
            "code": "robot.look('head')",
            "output": "",
            "error": None,
            "step_before": 0,
            "step_after": 0,
            "calls": [{"name": "look"}],
        },
    )
    episode.event(
        "runtime",
        "tool_results",
        data={
            "record": {
                "tool": "python",
                "call_id": "p2",
                "ok": True,
                "input": {"code": "unknown\nprint('never')"},
                "output": {"cell": 2, "exception": "NameError: unknown", "stdout": ""},
                "returned_images": [],
            }
        },
    )
    picture = recording.bytes(b"image", ".png")
    episode.event(
        "runtime",
        "code_policy.cell",
        data={
            "number": 3,
            "code": "robot.look('head')",
            "requested_images": [picture] * 13,
        },
    )
    rows = LiveExperiments(recording.root).snapshot(".")["events"]
    views = [EventPresentation(recording.root).describe(row) for row in rows]
    cells = [v["cell"] for v in views if "cell" in v]
    assert len(cells) == 3
    assert cells[0]["images_known"] is False
    assert cells[1]["images_known"] is True and cells[1]["images"] == []
    assert cells[1]["image_count"] == 0
    assert cells[1]["error"] == "NameError: unknown"  # transport ok is not cell success
    assert cells[1]["call_id"] == "p2"
    assert cells[2]["image_count"] == 13 and len(cells[2]["images"]) == 1


def test_http_lists_shared_robot_videos_without_copying_them(server, recording, tmp_path):
    source = tmp_path / "collection/sources/test-run"
    segment = "robot/episode_000/segment_000"
    relative = segment + "/videos/observation.images.overview/chunk-000/file-000.mp4"
    video = source / relative
    video.parent.mkdir(parents=True)
    video.write_bytes(b"0123456789")
    manifest_path = recording.root / "manifest.json"
    manifest = json.loads(manifest_path.read_text())
    manifest["dataset_store"] = {"root": str(tmp_path / "collection"), "source": "test-run"}
    manifest["datasets"] = {"episode_000": {"robot": [{"path": segment}]}}
    manifest_path.write_text(json.dumps(manifest))
    files = json.loads(request(server, "/api/media?run=run")[2])["files"]
    assert files == [{"path": "datasets/" + relative, "bytes": 10, "episode": "episode_000"}]
    url = "/api/file?" + urlencode({"run": "run", "path": files[0]["path"]})
    status, headers, body = request(server, url, headers={"Range": "bytes=2-5"})
    assert status == 206 and body == b"2345"
    assert headers["Content-Range"] == "bytes 2-5/10"
    for forbidden in [
        "datasets/../source.json",
        "datasets/source.json",
        "datasets/robot/episode_000/segment_001/videos/unlisted.mp4",
    ]:
        url = "/api/file?" + urlencode({"run": "run", "path": forbidden})
        assert request(server, url)[0] == 400
    assert not (recording.root / "media").exists()
    # Even a declared video cannot escape its own videos directory through a link.
    secret = tmp_path / "private.mp4"
    secret.write_bytes(b"private")
    video.unlink()
    video.symlink_to(secret)
    assert request(server, "/api/media?run=run")[0] == 400


def test_shell_progress_reaches_http_before_session_finishes(server, recording, tmp_path):
    from robouse_rsi.config.execution.policies.hexashell import HexaShellConfig
    from robouse_rsi.integrations.providers.codex_shell import CodexShellSession

    episode = recording.episode()
    session = CodexShellSession(HexaShellConfig(), tmp_path, tmp_path)
    session.process = SimpleNamespace(poll=lambda: None)
    path = tmp_path / "agent-events.jsonl"
    first = {"type": "item.completed", "item": {"type": "agent_message", "text": "开始抓取"}}
    second = {"type": "item.started", "item": {"type": "command_execution", "command": "robo obs"}}
    partial = json.dumps(second).encode()
    with episode.scope():
        session.record(
            "shell.session.started",
            prompt="Pick up scissors",
            model="test-model",
            training_eligible=False,
        )
        before = json.loads(request(server, "/api/llm?run=run")[2])
        path.write_bytes(json.dumps(first, ensure_ascii=False).encode() + b"\n" + partial[:25])
        assert session.poll() is None
        changed = json.loads(
            request(server, "/api/llm?" + urlencode({"run": "run", "cursor": before["cursor"]}))[2]
        )
        view = changed["items"][0]["interaction"]
        assert view["status"] == "Running"
        assert view["output"]["public_events"] == [first]
        assert changed["sessions"][0]["status"] == "running"
        assert changed["sessions"][0]["usage"] is None
        session.poll()
        same = json.loads(
            request(server, "/api/llm?" + urlencode({"run": "run", "cursor": changed["cursor"]}))[2]
        )
        assert same["unchanged"] is True
        with path.open("ab") as stream:
            stream.write(partial[25:] + b"\n")
        session.poll()
        session.poll()
        session.record(
            "shell.session.completed",
            returncode=0,
            accounting={"reported_usage": {"input_tokens": 50, "output_tokens": 5}},
            training_eligible=False,
        )
    after = json.loads(request(server, "/api/llm?run=run")[2])
    assert len(after["items"]) == 1
    assert after["items"][0]["interaction"]["status"] == "Returned"
    assert after["items"][0]["interaction"]["output"]["public_events"] == [first, second]
    assert after["sessions"][0]["usage"]["input_tokens"] == 50
    # The session contains observable public telemetry, not invented training rounds.
    from robouse_rsi.evaluation.records.experiments import events
    from robouse_rsi.runtime.datasets.dialogues import dialogue

    assert dialogue(events(recording.root, category="llm"), {}) is None
    episode.finish("completed")
    recording.finish("completed")


@pytest.mark.parametrize("legacy", [False, True])
def test_event_presentations_include_unified_source_log_and_prompt_previews(
    server, recording, legacy
):
    if legacy:
        make_legacy(recording)
    episode = recording.episode()
    episode.call(
        "llm",
        "generate",
        lambda: {
            "choices": [
                {
                    "message": {
                        "role": "assistant",
                        "content": None,
                        "tool_calls": [
                            {
                                "type": "function",
                                "function": {
                                    "name": "measure",
                                    "arguments": '{"target":"red mug"}',
                                },
                            }
                        ],
                    }
                }
            ]
        },
        {
            "model": "gpt-6-astra",
            "messages": [
                {"role": "system", "content": "You control two ARX X5 arms."},
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": "Task: Hang all the mugs on the mug rack."},
                        {"type": "text", "text": "[picture 1: head at start]"},
                    ],
                },
            ],
        },
        role="planner",
    )
    status, _, body = request(server, "/api/events?run=run")
    assert status == 200
    payload = json.loads(body)
    assert payload["events"]
    for ev in payload["events"]:
        view = payload["presentations"][ev["event_id"]]
        src = view["source"]
        assert src["run_dir"] == str(recording.root.resolve())
        assert src["evidence_dir"] == str(recording.root.resolve())
        assert src["log_path"] and src["log_path"].startswith(str(recording.root.resolve()))
        assert src["relative_path"].startswith("episodes/episode_000/")
    started = next(e for e in payload["events"] if e["event"] == "call.started")
    started_view = payload["presentations"][started["event_id"]]
    labels = {p["label"]: p["text"] for p in started_view["prompts"]}
    assert "You control two ARX X5 arms." in labels["System Prompt"]
    assert "Hang all the mugs" in labels["User Prompt"]
    completed = next(e for e in payload["events"] if e["event"] == "call.completed")
    completed_view = payload["presentations"][completed["event_id"]]
    assert "Tool call: measure" in completed_view["output_summary"]


def test_discover_episode_steps_and_thumbnail_endpoint(server, recording):
    png = (
        b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
        b"\x08\x02\x00\x00\x00\x90wS\xde\x00\x00\x00\x0cIDATx\x9cc\xf8\xcf\xc0"
        b"\x00\x00\x03\x01\x01\x00\x18\xdd\x8d\xb0\x00\x00\x00\x00IEND\xaeB`\x82"
    )
    episode = recording.episode()
    # Before any image exists, thumbnail returns 404 cleanly.
    assert request(server, "/api/thumbnail?run=run&episode=episode_000")[0] == 404
    ref = recording.bytes(png, ".png")
    episode.event(
        "benchmark",
        "observation.received",
        data={"record": {"step": 0, "images": {"overview": ref}}},
    )
    episode.finish("completed", verdict={"success": False, "steps": 121})
    recording.finish("completed")
    status, headers, body = request(server, "/api/thumbnail?run=run&episode=episode_000")
    assert status == 200
    assert headers["Content-Type"] == "image/png"
    assert body == png
    assert request(server, "/api/thumbnail?run=run&episode=../secret")[0] == 400
    runs_resp = json.loads(request(server, "/api/runs")[2])
    assert runs_resp["runs"][0]["episodes"]["episode_000"]["task"]["details"]["steps"] == 121


def test_unreadable_episode_result_keeps_other_episodes_in_sidebar(server, recording):
    for name in ("bad", "good"):
        episode = recording.episode(name)
        episode.finish("completed", verdict={"success": True, "steps": 9})
    (recording.root / "episodes/bad/result.json").write_text("{")
    listing = json.loads(request(server, "/api/runs")[2])
    assert listing["runs"][0]["episodes"]["good"]["task"]["details"]["steps"] == 9
    assert "bad" not in listing["runs"][0]["episodes"]
    assert listing["errors"][0]["episode"] == "bad"


def test_thumbnail_uses_the_same_interaction_read_limit_as_the_timeline(recording, monkeypatch):
    from robouse_rsi.evaluation.records import live
    from robouse_rsi.ui.views.thumbnails import episode_thumbnail

    episode = recording.episode()
    episode.event("benchmark", "observation.received", data={"record": {"step": 0}})
    directory = recording.root / "episodes/episode_000/benchmark"
    interaction = next(directory.glob("*.json"))
    # Lower the display budget so an ordinary interaction exceeds it.
    monkeypatch.setattr(live, "MAX_BATCH_BYTES", 32)
    read_text = type(interaction).read_text

    def checked_read(path, *args, **kwargs):
        assert path != interaction, "thumbnail parsed an over-budget interaction"
        return read_text(path, *args, **kwargs)

    monkeypatch.setattr(type(interaction), "read_text", checked_read)
    with pytest.raises(FileNotFoundError):
        episode_thumbnail(*LiveExperiments(recording.root.parent).run("run"), "episode_000")


def test_provider_events_preview_responses_input_and_public_tool_output(server, recording):
    ep = recording.episode()
    ep.event(
        "llm",
        "request.submitted",
        data={
            "body": {
                "instructions": "Sort the objects.",
                "input": [
                    {"role": "user", "content": [{"type": "input_text", "text": "Place the mug."}]}
                ],
            }
        },
    )
    ep.event(
        "llm",
        "response.received",
        data={"body": {"output": [{"type": "function_call", "name": "place", "arguments": "{}"}]}},
    )
    payload = json.loads(request(server, "/api/events?run=run")[2])
    views = {row["event"]: payload["presentations"][row["event_id"]] for row in payload["events"]}
    assert [p["text"] for p in views["request.submitted"]["prompts"]] == [
        "Sort the objects.",
        "Place the mug.",
    ]
    assert "place({})" in views["response.received"]["output_summary"]


def test_sidebar_downsizes_large_camera_frames_and_bounds_cache_entries(server, recording):
    image = pytest.importorskip("PIL.Image")
    episode = recording.episode()
    buf = io.BytesIO()
    image.new("RGB", (640, 480)).save(buf, "PNG", compress_level=0)
    recording.bytes(buf.getvalue(), ".png")
    status, headers, body = request(server, "/api/thumbnail?run=run&episode=" + episode.episode_id)
    assert status == 200
    assert headers["Content-Type"] == "image/jpeg"
    assert len(body) < 64 * 1024
    with image.open(io.BytesIO(body)) as preview:
        assert preview.size == (160, 120)
