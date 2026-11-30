"""Current camera images settle before playback can safely leave their frame."""

import threading
from urllib.parse import urlsplit

from test_ui_browser import browser as browser
from test_ui_playback_browser import observe

from openrsi.ui.server import DashboardHandler


def test_scene_images_load_offscreen_and_readiness_waits_for_all_cameras(browser, monkeypatch):
    client, episode = browser
    release = threading.Event()
    started = []
    lock = threading.Lock()
    original = DashboardHandler.dispatch

    def delayed(handler):
        if urlsplit(handler.path).path == "/api/image":
            with lock:
                started.append(handler.path)
            release.wait(10)
        return original(handler)

    monkeypatch.setattr(DashboardHandler, "dispatch", delayed)
    client.evaluate("document.querySelector('#scene').style.marginTop='15000px'")
    assert client.evaluate("RoboUseScene.isReady()")
    try:
        observe(episode, 0)
        client.wait("document.querySelectorAll('#scene-images img').length === 3")
        client.wait(
            "[...document.querySelectorAll('#scene-images img')].every(image=>image.loading==='eager')"
        )
        assert not client.evaluate("RoboUseScene.isReady()")
        assert (
            client.evaluate("document.querySelector('#scene-images').getAttribute('aria-busy')")
            == "true"
        )
        assert "Loading cameras…" in client.evaluate(
            "document.querySelector('#scene-note').textContent"
        )
        client.evaluate("drawScene(false)")
        assert "Loading cameras…" in client.evaluate(
            "document.querySelector('#scene-note').textContent"
        )
        # Offscreen current-frame images must fetch without waiting for scroll.
        assert client.evaluate(
            "document.querySelector('#scene').getBoundingClientRect().top > innerHeight + 10000"
        )
        deadline = threading.Event()
        for _ in range(50):
            with lock:
                if len(started) == 3:
                    break
            deadline.wait(0.05)
        assert len(started) == 3
        assert not client.evaluate("RoboUseScene.isReady()")
    finally:
        release.set()
    client.wait("RoboUseScene.isReady()")
    client.wait("document.querySelector('#scene-images').getAttribute('aria-busy') === 'false'")
    assert "Loading cameras" not in client.evaluate(
        "document.querySelector('#scene-note').textContent"
    )
    assert client.evaluate(
        "[...document.querySelectorAll('#scene-images img')].every(image=>image.naturalWidth>0)"
    )
    assert client.evaluate("document.querySelector('#scene-step').textContent") == "Step 0"
    assert (
        client.evaluate("document.querySelector('#framework-play').getAttribute('aria-pressed')")
        == "false"
    )


def test_camera_errors_settle_without_blocking_or_publishing_a_new_position(browser, monkeypatch):
    client, episode = browser
    original = DashboardHandler.dispatch

    def unavailable(handler):
        if urlsplit(handler.path).path == "/api/image":
            handler.json_response({"error": "Test camera unavailable"}, 404)
            return
        return original(handler)

    monkeypatch.setattr(DashboardHandler, "dispatch", unavailable)
    observe(episode, 0)
    client.wait(
        "document.querySelectorAll('#scene-images img').length === 3 && RoboUseScene.isReady()"
    )
    client.wait("document.querySelector('#scene-images').getAttribute('aria-busy') === 'false'")
    assert "Loading cameras" not in client.evaluate(
        "document.querySelector('#scene-note').textContent"
    )
    assert client.evaluate(
        "[...document.querySelectorAll('#scene-images .image-load-error')].every(error=>!error.hidden)"
    )
    assert client.evaluate("document.querySelector('#scene-step').textContent") == "Step 0"
    assert (
        client.evaluate("document.querySelector('#framework-play').getAttribute('aria-pressed')")
        == "false"
    )


def test_playback_frame_bridge_is_silent_and_accepts_only_loaded_observations(browser):
    client, episode = browser
    observe(episode, 0)
    observe(episode, 1)
    client.wait("document.querySelector('#frame-select').options.length === 2")
    client.evaluate(
        "window.scenePositionEvents=0; document.addEventListener('rsi:scene-position',()=>scenePositionEvents++)"
    )
    assert client.evaluate(
        "RoboUseScene.setFrame(RoboUseScene.getFrames().find(frame=>frame.view.step===1))"
    )
    client.evaluate("drawScene()")
    assert client.evaluate("document.querySelector('#scene-step').textContent") == "Step 1"
    assert client.evaluate("scenePositionEvents") == 0
    assert client.evaluate(
        "viewState.position===null && !viewState.latest && viewState.scrubbing===null"
    )
    assert not client.evaluate("RoboUseScene.setFrame({identity:'missing:999'})")
    assert client.evaluate("document.querySelector('#scene-step').textContent") == "Step 1"
    assert client.evaluate("scenePositionEvents") == 0
    client.evaluate("document.querySelector('#previous-frame').click()")
    assert client.evaluate("scenePositionEvents") == 1
    assert client.evaluate("document.querySelector('#scene-step').textContent") == "Step 0"
