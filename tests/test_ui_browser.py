"""Browser regressions for complete LLM/tool and policy reading views.

Uses an installed Chromium and websockets; no model or simulator calls.
"""

import json
import shutil
import subprocess
import sys
import threading
import time
from urllib.request import urlopen

import pytest

from robouse_rsi.runtime.recording import ExperimentRecorder
from robouse_rsi.ui.server import DashboardServer


class Browser:
    def __init__(self, socket):
        self.socket, self.sequence = socket, 0

    def evaluate(self, expression):
        self.sequence += 1
        self.socket.send(
            json.dumps(
                {
                    "id": self.sequence,
                    "method": "Runtime.evaluate",
                    "params": {
                        "expression": expression,
                        "returnByValue": True,
                        "awaitPromise": True,
                    },
                }
            )
        )
        while True:
            response = json.loads(self.socket.recv(timeout=20))
            if response.get("id") == self.sequence:
                assert "error" not in response, response
                result = response["result"]
                assert "exceptionDetails" not in result, result
                return result["result"].get("value")

    def wait(self, expression):
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline:
            if self.evaluate(expression):
                return
            time.sleep(0.1)
        pytest.fail(f"Browser condition timed out: {expression}")


@pytest.fixture
def browser(tmp_path):
    chrome = shutil.which("google-chrome") or shutil.which("chromium")
    if not chrome:
        pytest.skip("Chromium is required for DOM regression tests")
    connect = pytest.importorskip("websockets.sync.client").connect
    recording = ExperimentRecorder(tmp_path / "run", {"task": "ui_browser"})
    episode = recording.episode()
    server = DashboardServer(tmp_path, port=0)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    profile = tmp_path / "browser"
    process = subprocess.Popen(
        [
            chrome,
            "--headless=new",
            "--disable-gpu",
            "--disable-background-networking",
            "--no-first-run",
            "--no-default-browser-check",
            f"--user-data-dir={profile}",
            "--remote-debugging-port=0",
            server.url + "/?run=run",
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    socket = None
    try:
        deadline = time.monotonic() + 20
        port_file = profile / "DevToolsActivePort"
        while not port_file.exists() and time.monotonic() < deadline:
            assert process.poll() is None
            time.sleep(0.1)
        port = int(port_file.read_text().splitlines()[0])
        with urlopen(f"http://127.0.0.1:{port}/json/list", timeout=10) as response:
            page = next(p for p in json.load(response) if p["type"] == "page")
        socket = connect(page["webSocketDebuggerUrl"], max_size=16 * 1024 * 1024)
        client = Browser(socket)
        client.dashboard_server = server
        client.wait("!!document.querySelector('.traj-card')")
        yield client, episode
    finally:
        if socket:
            socket.close()
        process.terminate()
        try:
            process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()
        server.shutdown()
        server.server_close()
        thread.join()
        recording.close()


def test_default_viewer_displays_real_records_and_polls(browser):
    client, episode = browser
    episode.call(
        "llm",
        "generate",
        lambda: {"answer": "grasp bowl"},
        {"prompt": "real observation"},
        role="planner",
    )
    client.wait("document.querySelectorAll('.ev-item').length >= 2")
    assert client.evaluate("document.title") == "RoboUse-RSI · Trajectory Viewer"
    assert client.evaluate("!document.querySelector('#demo-btn')")
    client.evaluate(
        "document.querySelectorAll('.ev-item')[document.querySelectorAll('.ev-item').length-1].click()"
    )
    client.evaluate("document.querySelector('#btn-open-detail').click()")
    client.wait("document.querySelector('#detail-body').textContent.includes('grasp bowl')")
    assert "Unscored" in client.evaluate("document.getElementById('meta-result').textContent")
    episode.finish("completed", verdict={"success": False})
    client.wait("document.getElementById('meta-result').textContent.includes('Failed')")


def test_viewer_scopes_deep_link_and_switches_episodes(browser):
    client, first = browser
    second = first.experiment.episode("episode_001")
    for episode, answer in [(first, "first episode only"), (second, "second episode only")]:
        episode.call("llm", "generate", lambda: {"answer": answer}, {"prompt": "inspect"})
    client.evaluate("location.search = '?run=run&episode=episode_001'")
    client.wait(
        "document.querySelectorAll('.traj-card').length === 2 && document.querySelectorAll('.ev-item').length >= 2"
    )
    for expected, other in [
        ("second episode only", "first episode only"),
        ("first episode only", "second episode only"),
    ]:
        client.evaluate("document.querySelector('.ev-item:last-child').click()")
        client.evaluate("document.querySelector('#btn-open-detail').click()")
        client.wait(f"document.querySelector('#detail-body').textContent.includes('{expected}')")
        assert other not in client.evaluate("document.querySelector('#detail-body').textContent")
        client.evaluate("document.querySelector('#detail-dialog').close()")
        if expected.startswith("second"):
            client.evaluate("document.querySelector('.traj-card').click()")
            client.wait(
                "location.search.includes('episode_000') && document.querySelectorAll('.ev-item').length >= 2"
            )


def test_packaged_recording_opens_in_viewer_and_website(browser):
    from robouse_rsi.utils.paths import bundled_root

    client, _ = browser
    root = bundled_root() / "website/static/ui/recordings"
    recordings = [
        json.loads((root / path).read_bytes())
        for path in json.loads((root / "index.json").read_bytes())
    ]
    episode = recordings[0]
    client.evaluate("document.querySelector('.demo-link').click()")
    client.wait("document.getElementById('cam-img-1')?.naturalWidth > 0")
    assert client.evaluate("document.querySelectorAll('.ev-item').length") == len(episode["events"])
    assert "Failed" in client.evaluate("document.getElementById('meta-result').textContent")
    client.evaluate("document.querySelector('.ev-item:last-child').click()")
    client.wait("document.getElementById('cam-img-1').src.includes('059-head.jpg')")

    assert client.evaluate("document.querySelectorAll('.traj-card').length") == len(recordings)
    for replay in recordings[1:]:
        run_id = replay["id"]
        camera = replay["cameras"][1]
        last_frame = f"{replay['frameSteps'][-1]:03}-{camera['key']}"
        client.evaluate(f"document.querySelector('[data-run-id={run_id}]').click()")
        assert client.evaluate("document.getElementById('cam-img-1').alt") == camera["label"]
        client.evaluate("document.querySelector('.ev-item:last-child').click()")
        client.wait(
            f"document.getElementById('cam-img-1').src.includes('{last_frame}')"
            " && document.getElementById('cam-img-1').naturalWidth > 0"
        )
        assert replay["outcome"]["label"] in client.evaluate(
            "document.getElementById('meta-result').textContent"
        )
        client.evaluate("document.getElementById('open-video-btn').click()")
        client.wait("document.getElementById('modal-video').readyState >= 1")
        client.evaluate("document.getElementById('video-dialog').close()")
        if replay.get("timeBase") == "simulation":
            assert "sim" in client.evaluate("document.getElementById('time-readout').textContent")
        if run_id == "prepare_coffee":
            assert client.evaluate("document.querySelector('.token-card').hidden")

    with subprocess.Popen(
        [sys.executable, "-m", "robouse_rsi", "website", "--port", "0"],
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        text=True,
    ) as website:
        try:
            url = website.stdout.readline().strip().split()[-1]
            client.evaluate(f"location.href = {json.dumps(url)}")
            client.wait("document.querySelector('#benchmark-results tr') !== null")
            client.evaluate("document.getElementById('benchmark-tab-robocasa').click()")
            client.wait(
                "document.getElementById('benchmark-name').textContent.includes('RoboCasa')"
            )
            client.evaluate("document.querySelector('#interface iframe').scrollIntoView()")
            client.wait(
                "document.querySelector('#interface iframe').contentDocument"
                "?.getElementById('cam-img-1')?.naturalWidth > 0"
            )
            client.evaluate(
                "document.querySelector('#interface iframe').contentDocument"
                ".querySelector('.ev-item:last-child').click()"
            )
            client.wait(
                "document.querySelector('#interface iframe').contentDocument"
                ".getElementById('cam-img-1').src.includes('059-head.jpg')"
            )
        finally:
            website.terminate()
