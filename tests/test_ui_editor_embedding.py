"""Editor embedding is opt-in and cannot expose experiment launch controls."""

import json
import threading
from contextlib import contextmanager
from http.client import HTTPConnection

import pytest
from test_ui_browser import browser  # noqa: F401 -- shared real Chromium fixture

from openrsi.ui.server import DashboardServer


@contextmanager
def running_server(root, **options):
    with DashboardServer(root, port=0, **options) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield server
        finally:
            server.shutdown()
            thread.join(timeout=5)


def request(server, path, *, method="GET", headers=None, body=None):
    connection = HTTPConnection("127.0.0.1", server.server_port, timeout=5)
    connection.request(method, path, headers=headers or {}, body=body)
    response = connection.getresponse()
    result = response.status, dict(response.getheaders()), response.read()
    connection.close()
    return result


def directives(headers):
    return {
        parts[0]: parts[1:]
        for item in headers["Content-Security-Policy"].split(";")
        if (parts := item.strip().split())
    }


def test_default_server_keeps_embedding_disabled(tmp_path):
    with running_server(tmp_path) as server:
        for path in ("/", "/ui4/"):
            status, headers, body = request(server, path)
            assert status == 200 and body
            assert directives(headers)["frame-ancestors"] == ["'none'"]


def test_editor_mode_allows_only_desktop_editor_ancestors(tmp_path):
    with running_server(tmp_path, allow_editor_embedding=True) as server:
        status, headers, body = request(server, "/ui4/")
        assert status == 200 and b"UI 4.0" in body
        policy = directives(headers)
        assert policy["frame-ancestors"] == [
            "'self'",
            "vscode-webview:",
            "vscode-file://vscode-app",
        ]
        assert policy["default-src"] == ["'self'"]
        assert policy["script-src"] == ["'self'"]
        assert policy["style-src"] == ["'self'"]
        assert policy["object-src"] == ["'none'"]
        assert headers["X-Content-Type-Options"] == "nosniff"


def test_editor_mode_remains_read_only_even_for_same_origin_posts(tmp_path):
    with running_server(tmp_path, allow_editor_embedding=True) as server:
        for path in ("/api/experiments/start", "/api/experiments/cancel"):
            status, _, body = request(
                server,
                path,
                method="POST",
                headers={
                    "Origin": f"http://127.0.0.1:{server.server_port}",
                    "Content-Type": "application/json",
                },
                body=b'{"id":"never-launch"}',
            )
            assert status == 405
            assert "read-only" in json.loads(body)["error"]


def test_editor_mode_still_rejects_nonlocal_host(tmp_path):
    with running_server(tmp_path, allow_editor_embedding=True) as server:
        for path in ("/ui4/", "/api/runs"):
            status, _, body = request(
                server, path, headers={"Host": f"attacker.invalid:{server.server_port}"}
            )
            assert status == 403
            assert json.loads(body)["error"] == "Local access only"


def test_embedding_cannot_be_combined_with_a_launcher(tmp_path):
    with pytest.raises(ValueError):
        DashboardServer(tmp_path, port=0, launcher=object(), allow_editor_embedding=True)


def test_cli_passes_editor_embedding_option_without_enabling_a_launcher(tmp_path, monkeypatch):
    from openrsi.cli.analysis_commands import ui
    from openrsi.ui import server as server_module

    calls = []
    monkeypatch.setattr(
        server_module, "serve", lambda *args, **kwargs: calls.append((args, kwargs))
    )
    assert ui([str(tmp_path), "--port", "0", "--allow-editor-embedding"]) == 0
    assert calls == [((tmp_path, 0), {"launcher": None, "allow_editor_embedding": True})]


def test_editor_mode_renders_ui4_and_preserved_streams_inside_an_iframe(browser):  # noqa: F811
    client, _ = browser
    client.dashboard_server.allow_editor_embedding = True
    client.evaluate(
        "(() => { const frame = document.createElement('iframe'); "
        "frame.id = 'editor-preview'; frame.src = '/ui4/?run=run'; "
        "document.body.append(frame); return true; })()"
    )
    client.wait(
        "(() => { const doc = document.getElementById('editor-preview').contentDocument; "
        "return !!doc && doc.querySelectorAll('.function-card').length === 5 "
        "&& !!doc.getElementById('llm-events') && !!doc.getElementById('policy-events'); })()"
    )
    assert (
        client.evaluate("document.getElementById('editor-preview').contentDocument.title")
        == "RoboUse-RSI · UI 4.0"
    )
    assert client.evaluate(
        "(() => { const doc = document.getElementById('editor-preview').contentDocument; "
        "return Array.from(doc.querySelectorAll('#panels > section'))"
        ".map(node => node.getAttribute('aria-label')); })()"
    ) == ["LLM logs", "Policy logs"]
