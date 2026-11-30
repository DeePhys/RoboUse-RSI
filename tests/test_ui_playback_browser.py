"""The camera and framework timelines share one paused, recorded position."""

import json
import threading
from datetime import datetime, timedelta, timezone
from itertools import count

import numpy as np
from test_ui_browser import browser as browser

from openrsi.runtime.recording import ExperimentRecorder
from openrsi.ui.server import DashboardHandler


def recorded_clock(monkeypatch):
    start = datetime.now(timezone.utc)
    ticks = count()
    monkeypatch.setattr(
        "openrsi.runtime.recording.now",
        lambda: (start + timedelta(seconds=next(ticks))).isoformat(),
    )


def observe(episode, step, shade=0):
    episode.event(
        "benchmark",
        "observation.received",
        data={
            "record": {
                "step": step,
                "images": {
                    camera: np.full((4, 4, 3), (shade + step + offset) % 256, dtype=np.uint8)
                    for camera, offset in [("head", 0), ("left_hand", 40), ("right_hand", 80)]
                },
            }
        },
    )


def boundary(episode, category, operation, identifier, phase):
    episode.event(
        category,
        "call." + phase,
        role="policy" if category == "policy" else "evaluator",
        operation_id=identifier,
        data={
            "operation": operation,
            "input_ref" if phase == "started" else "output_ref": {"marker": identifier},
        },
    )


def phased_recording(episode):
    observe(episode, 0)
    boundary(episode, "policy", "predict_actions", "predict", "started")
    observe(episode, 5)
    boundary(episode, "policy", "predict_actions", "predict", "completed")
    boundary(episode, "benchmark", "get_score", "verify", "started")
    observe(episode, 9)
    boundary(episode, "benchmark", "get_score", "verify", "completed")


def chunk_recording(episode):
    def observation(step):
        return {
            "step": step,
            "images": {
                camera: np.full((4, 4, 3), step * 30 + offset, dtype=np.uint8)
                for camera, offset in [("head", 0), ("left_hand", 40), ("right_hand", 80)]
            },
        }

    episode.event("benchmark", "observation.received", data={"record": observation(0)})
    boundary(episode, "policy", "predict_actions", "chunk-policy", "started")
    boundary(episode, "policy", "predict_actions", "chunk-policy", "completed")
    boundary(episode, "benchmark", "execute", "chunk", "started")
    for step in range(1, 4):
        episode.event(
            "benchmark",
            "robot.transition",
            data={
                "action": [0.1],
                "observation": observation(step - 1),
                "next_observation": observation(step),
            },
        )
    boundary(episode, "benchmark", "execute", "chunk", "completed")
    episode.event("benchmark", "observation.received", data={"record": observation(3)})


def track_decoded_cameras(client):
    client.evaluate("""
        window.decodedCameraSteps=[];
        window.recordDecodedCameras=()=>{
          const images=[...document.querySelectorAll('#scene-images img')];
          const step=document.querySelector('#scene-step').textContent;
          if(images.length===3 && images.every(image=>image.complete && image.naturalWidth>0 && !image.hidden)
              && decodedCameraSteps.at(-1)!==step) decodedCameraSteps.push(step);
        };
        document.addEventListener('load',event=>{
          if(event.target.matches('#scene-images img')) recordDecodedCameras();
        },true);
        new MutationObserver(recordDecodedCameras).observe(document.querySelector('#scene-images'),{childList:true});
        recordDecodedCameras();
    """)


def open_workspace(client, frames):
    client.evaluate(
        "window.playbackTestNavigating=true; "
        f"location.href={json.dumps(client.dashboard_server.url + '/?run=run')}"
    )
    client.wait(
        "!window.playbackTestNavigating && "
        "document.querySelectorAll('#framework-nodes .fw-node').length === 5 && "
        "typeof state !== 'undefined' && state.cursor !== '' && !state.more && "
        f"document.querySelector('#frame-select').options.length === {frames}"
    )


def seek(client, control, index):
    client.evaluate(
        f"document.querySelector('#{control}').value={index}; "
        f"document.querySelector('#{control}').dispatchEvent(new Event('input'))"
    )


def flow_index(client, title, phase=None, occurrence=0):
    """Find a recorded event through the public slider and its visible label."""
    result = client.evaluate(
        "(() => { const seek=document.querySelector('#framework-seek'); let seen=0; "
        "for(let index=0;index<=Number(seek.max);index++){ seek.value=index; "
        "seek.dispatchEvent(new Event('input')); "
        "const text=document.querySelector('#framework-step-title').textContent; "
        f"if(text.includes({json.dumps(title)}) && "
        f"({json.dumps(phase)} === null || text.endsWith({json.dumps(phase)}))) "
        f"{{ if(seen++ === {occurrence}) return index; }} "
        "} return null; })()"
    )
    assert result is not None, (
        title,
        phase,
        client.evaluate("document.querySelector('#framework-step-title').textContent"),
    )
    return result


def camera_sources(client):
    return client.evaluate(
        "[...document.querySelectorAll('#scene-images img')].map(image=>image.getAttribute('src'))"
    )


def assert_paused(client):
    for selector in ["#framework-play", "#framework-follow", "#latest-frame"]:
        assert (
            client.evaluate(f"document.querySelector('{selector}').getAttribute('aria-pressed')")
            == "false"
        )


def assert_scene(client, step, sources=None):
    assert client.evaluate("document.querySelector('#scene-step').textContent") == f"Step {step}"
    assert client.evaluate("document.querySelectorAll('#scene-images img').length") == 3
    if sources is not None:
        assert camera_sources(client) == sources


def test_open_append_reload_and_run_switch_keep_both_timelines_paused(browser, monkeypatch):
    client, episode = browser
    recorded_clock(monkeypatch)
    phased_recording(episode)
    other = ExperimentRecorder(episode.experiment.root.parent / "other", {"task": "other"})
    other_episode = other.episode()
    observe(other_episode, 0, shade=120)
    observe(other_episode, 2, shade=120)
    try:
        open_workspace(client, 3)
        assert_paused(client)
        assert_scene(client, 0)
        title = client.evaluate("document.querySelector('#framework-step-title').textContent")
        sources = camera_sources(client)
        observe(episode, 12)
        boundary(episode, "policy", "predict_actions", "later", "started")
        client.wait("document.querySelector('#frame-select').options.length === 4")
        client.evaluate("new Promise(resolve=>setTimeout(resolve,1200))")
        assert_paused(client)
        assert_scene(client, 0, sources)
        assert (
            client.evaluate("document.querySelector('#framework-step-title').textContent") == title
        )

        client.evaluate("document.querySelector('#framework-follow').click()")
        assert_scene(client, 12)
        open_workspace(client, 4)
        assert_paused(client)
        assert_scene(client, 0, sources)

        client.evaluate("document.querySelector('#framework-play').click()")
        assert (
            client.evaluate(
                "document.querySelector('#framework-play').getAttribute('aria-pressed')"
            )
            == "true"
        )
        client.wait("document.querySelector('.run-item[data-key=other]') !== null")
        client.evaluate("document.querySelector('.run-item[data-key=other]').click()")
        client.wait(
            "document.querySelector('#frame-select').options.length === 2 && document.querySelector('#scene-step').textContent === 'Step 0'"
        )
        assert_paused(client)
        assert camera_sources(client) != sources
        assert all("run=other" in source for source in camera_sources(client))
    finally:
        other.close()


def test_framework_call_phases_and_camera_selection_share_recorded_position(browser, monkeypatch):
    client, episode = browser
    recorded_clock(monkeypatch)
    phased_recording(episode)
    open_workspace(client, 3)

    images = {}
    for index, step in enumerate([0, 5, 9]):
        seek(client, "frame-seek", index)
        images[step] = camera_sources(client)
        assert_scene(client, step)
    assert len({tuple(sources) for sources in images.values()}) == 3

    for title, phase, step in [
        ("predict actions", "Started", 0),
        ("predict actions", "Returned", 5),
        ("get score", "Started", 5),
        ("get score", "Returned", 9),
    ]:
        index = flow_index(client, title, phase)
        seek(client, "framework-seek", index)
        assert_scene(client, step, images[step])
        assert_paused(client)

    seek(client, "frame-seek", 1)
    assert_scene(client, 5, images[5])
    assert "Recorded observation" in client.evaluate(
        "document.querySelector('#framework-step-title').textContent"
    )
    middle_position = client.evaluate("document.querySelector('#framework-seek').value")
    client.evaluate(
        "document.querySelector('#frame-select').selectedIndex=2; document.querySelector('#frame-select').dispatchEvent(new Event('change'))"
    )
    assert_scene(client, 9, images[9])
    assert int(client.evaluate("document.querySelector('#framework-seek').value")) > int(
        middle_position
    )
    client.evaluate("document.querySelector('#previous-frame').click()")
    assert_scene(client, 5, images[5])
    assert client.evaluate("document.querySelector('#framework-seek').value") == middle_position


def test_archived_camera_frames_highlight_execution_and_keep_context_ingestion_separate(
    browser, monkeypatch
):
    client, episode = browser
    recorded_clock(monkeypatch)
    observation_ids = []
    for step in range(3):
        episode.event(
            "runtime",
            "call.started",
            role="policy",
            operation_id=f"update-{step}",
            data={
                "operation": "update_obs",
                "input_ref": {"step": step},
            },
        )
        observation_ids.append(
            episode.event(
                "benchmark",
                "observation.received",
                data={
                    "source": "observations.jsonl",
                    "record": {
                        "step": step,
                        "images": {
                            camera: np.full((4, 4, 3), step * 30 + offset, dtype=np.uint8)
                            for camera, offset in [
                                ("head", 0),
                                ("left_hand", 40),
                                ("right_hand", 80),
                            ]
                        },
                    },
                },
            )
        )
        episode.event(
            "runtime",
            "call.completed",
            role="policy",
            operation_id=f"update-{step}",
            data={
                "operation": "update_obs",
                "output_ref": None,
            },
        )
        if step == 0:
            episode.event(
                "runtime", "context_window", data={"record": {"turn": 1, "retained_chunks": 2}}
            )

    open_workspace(client, 3)
    for step, event_id in enumerate(observation_ids):
        seek(client, "frame-seek", step)
        assert_scene(client, step)
        assert client.evaluate(
            "[...document.querySelectorAll('.fw-node.active')].map(node=>node.dataset.module)"
        ) == ["execution"]
        assert (
            "scene observation"
            in client.evaluate(
                "document.querySelector('#framework-step-title').textContent"
            ).lower()
        )
        assert client.evaluate("RoboUseScene.getSelected().event.event_id") == event_id
        assert client.evaluate(
            "RoboUseScene.getSelected().event.timestamp === state.events.benchmark.find(event=>event.event_id===RoboUseScene.getSelected().event.event_id).timestamp"
        )

    seek(client, "frame-seek", 0)
    first_sources = camera_sources(client)
    client.evaluate("document.querySelector('#framework-inspect').click()")
    client.evaluate("""
        (()=>{
          const source=document.querySelector('#framework-detail-body > .developer-details');
          source.open=true;
          for(let level=0;level<3;level++) for(const item of source.querySelectorAll('details.tree')) {
            item.open=true; item.dispatchEvent(new Event('toggle'));
          }
        })()
    """)
    assert observation_ids[0] in client.evaluate(
        "document.querySelector('#framework-detail-body').textContent"
    )
    assert "observations.jsonl" in client.evaluate(
        "document.querySelector('#framework-detail-body').textContent"
    )
    client.evaluate(
        "document.querySelector('#framework-dialog').close(); document.querySelector('#framework-next').click()"
    )
    assert client.evaluate(
        "[...document.querySelectorAll('.fw-node.active')].map(node=>node.dataset.module)"
    ) == ["context"]
    assert "Update observation history" in client.evaluate(
        "document.querySelector('#framework-step-title').textContent"
    )
    assert_scene(client, 0, first_sources)
    flow_index(client, "Assemble model context", "Recorded")
    assert client.evaluate(
        "[...document.querySelectorAll('.fw-node.active')].map(node=>node.dataset.module)"
    ) == ["context"]
    assert_scene(client, 0, first_sources)
    # Starting the next context update must not borrow its not-yet-recorded frame.
    flow_index(client, "Update policy observation", "Started", occurrence=1)
    assert_scene(client, 0, first_sources)

    seek(client, "frame-seek", 0)
    client.wait(
        "[...document.querySelectorAll('#scene-images img')].every(image=>image.complete && image.naturalWidth>0)"
    )
    client.evaluate("""
        window.cameraModuleSnapshots=[];
        window.captureCameraModule=()=>{
          const images=[...document.querySelectorAll('#scene-images img')];
          const frame=RoboUseScene.getSelected();
          if(images.length!==3 || !images.every(image=>image.complete && image.naturalWidth>0 && !image.hidden)
              || cameraModuleSnapshots.at(-1)?.eventId===frame?.event.event_id) return;
          cameraModuleSnapshots.push({
            step:frame.view.step, eventId:frame.event.event_id,
            modules:[...document.querySelectorAll('.fw-node.active')].map(node=>node.dataset.module),
            title:document.querySelector('#framework-step-title').textContent
          });
        };
        document.addEventListener('load',event=>{
          if(event.target.matches('#scene-images img')) captureCameraModule();
        },true);
        new MutationObserver(captureCameraModule).observe(document.querySelector('#scene-images'),{childList:true});
        captureCameraModule();
        document.querySelector('#framework-play').click();
    """)
    client.wait(
        "cameraModuleSnapshots.length===3 && document.querySelector('#framework-play').getAttribute('aria-pressed')==='false'"
    )
    snapshots = client.evaluate("cameraModuleSnapshots")
    assert [snapshot["step"] for snapshot in snapshots] == [0, 1, 2]
    assert [snapshot["eventId"] for snapshot in snapshots] == observation_ids
    assert all(snapshot["modules"] == ["execution"] for snapshot in snapshots)
    assert all("scene observation" in snapshot["title"].lower() for snapshot in snapshots)
    assert_scene(client, 2)
    assert_paused(client)


def test_explicit_play_and_follow_advance_cameras_and_camera_seek_pauses_both(browser, monkeypatch):
    client, episode = browser
    recorded_clock(monkeypatch)
    phased_recording(episode)
    open_workspace(client, 3)
    seek(client, "frame-seek", 0)
    client.evaluate("document.querySelector('#framework-play').click()")
    client.wait("document.querySelector('#scene-step').textContent === 'Step 5'")
    assert (
        client.evaluate("document.querySelector('#framework-play').getAttribute('aria-pressed')")
        == "true"
    )
    seek(client, "frame-seek", 0)
    assert_paused(client)
    client.evaluate("new Promise(resolve=>setTimeout(resolve,1200))")
    assert_scene(client, 0)

    client.evaluate("document.querySelector('#latest-frame').click()")
    assert_scene(client, 9)
    assert (
        client.evaluate("document.querySelector('#framework-follow').getAttribute('aria-pressed')")
        == "true"
    )
    observe(episode, 12)
    client.wait("document.querySelector('#scene-step').textContent === 'Step 12'")
    assert client.evaluate(
        "document.querySelector('#framework-seek').value === document.querySelector('#framework-seek').max"
    )
    client.evaluate("document.querySelector('#latest-frame').click()")
    assert_paused(client)
    flow_position = client.evaluate("document.querySelector('#framework-step-title').textContent")
    observe(episode, 20)
    client.wait("document.querySelector('#frame-select').options.length === 5")
    assert_scene(client, 12)
    assert (
        client.evaluate("document.querySelector('#framework-step-title').textContent")
        == flow_position
    )

    client.evaluate("document.querySelector('#framework-follow').click()")
    assert_scene(client, 20)
    assert (
        client.evaluate("document.querySelector('#latest-frame').getAttribute('aria-pressed')")
        == "true"
    )
    seek(client, "framework-seek", 1)
    assert_paused(client)


def test_event_playback_decodes_every_frame_inside_an_action_chunk(browser, monkeypatch):
    client, episode = browser
    recorded_clock(monkeypatch)
    chunk_recording(episode)
    open_workspace(client, 4)
    assert not client.evaluate("document.querySelector('#framework-view')")
    assert "events" in client.evaluate("document.querySelector('#framework-position').textContent")
    client.wait(
        "[...document.querySelectorAll('#scene-images img')].every(image=>image.complete && image.naturalWidth>0)"
    )
    track_decoded_cameras(client)
    client.evaluate("document.querySelector('#framework-play').click()")
    client.wait("decodedCameraSteps.includes('Step 3')")
    assert client.evaluate("decodedCameraSteps") == ["Step 0", "Step 1", "Step 2", "Step 3"]
    assert client.evaluate(
        "[...document.querySelectorAll('#scene-images img')].every(image=>image.complete && image.naturalWidth>0 && !image.hidden)"
    )
    client.evaluate(
        "if(document.querySelector('#framework-play').getAttribute('aria-pressed')==='true')document.querySelector('#framework-play').click()"
    )
    # Manual event navigation still shows the observation that existed when
    # the call returned; playback also visits frames saved inside that call.
    flow_index(client, "execute", "Returned")
    assert_scene(client, 3)


def test_play_crosses_decisions_resumes_and_stays_in_its_trajectory(browser, monkeypatch):
    client, episode = browser
    recorded_clock(monkeypatch)

    def decision(identifier, phase):
        episode.event(
            "runtime",
            "call." + phase,
            role="policy",
            operation_id=identifier,
            data={
                "operation": "get_action",
                "service_id": "policy",
                "input_ref" if phase == "started" else "output_ref": {"marker": identifier},
            },
        )

    # RoboICL records its initial observation before asking for a decision.
    # Neither setup nor the end of a decision may stop trajectory playback.
    observe(episode, 0)
    decision("first-decision", "started")
    episode.event("runtime", "context_window", data={"record": {"turn": 1}})
    decision("first-decision", "completed")
    boundary(episode, "benchmark", "execute", "first-execution", "started")
    observe(episode, 1)
    observe(episode, 2)
    boundary(episode, "benchmark", "execute", "first-execution", "completed")
    decision("second-decision", "started")
    episode.event("runtime", "context_window", data={"record": {"turn": 2}})
    decision("second-decision", "completed")
    observe(episode, 3)
    episode.finish("benchmark_terminal")
    other_episode = episode.experiment.episode("episode_001")
    observe(other_episode, 0, shade=120)
    observe(other_episode, 1, shade=120)
    other_episode.finish("benchmark_terminal")
    episode.experiment.finish("benchmark_terminal")

    open_workspace(client, 6)
    assert_paused(client)
    assert_scene(client, 0)
    assert not client.evaluate("document.querySelector('#framework-view')")
    client.wait(
        "[...document.querySelectorAll('#scene-images img')].every(image=>image.complete && image.naturalWidth>0)"
    )
    track_decoded_cameras(client)
    client.evaluate("document.querySelector('#framework-play').click()")
    client.wait("decodedCameraSteps.includes('Step 1')")
    assert (
        client.evaluate("document.querySelector('#framework-play').getAttribute('aria-pressed')")
        == "true"
    )
    client.evaluate("document.querySelector('#framework-play').click()")
    assert_paused(client)
    title = client.evaluate("document.querySelector('#framework-step-title').textContent")
    sources = camera_sources(client)
    client.evaluate("new Promise(resolve=>setTimeout(resolve,1100))")
    assert_scene(client, 1, sources)
    assert client.evaluate("document.querySelector('#framework-step-title').textContent") == title

    client.evaluate("document.querySelector('#framework-play').click()")
    assert_scene(client, 1, sources)
    client.wait(
        "decodedCameraSteps.includes('Step 3') && document.querySelector('#framework-play').getAttribute('aria-pressed')==='false'"
    )
    assert client.evaluate("decodedCameraSteps") == ["Step 0", "Step 1", "Step 2", "Step 3"]
    assert_scene(client, 3)
    assert_paused(client)
    assert "Decision 2" in client.evaluate(
        "document.querySelector('#framework-position').textContent"
    )
    assert "Trajectory 1" in client.evaluate(
        "document.querySelector('#frame-select').selectedOptions[0].text"
    )
    assert client.evaluate(
        "[...document.querySelectorAll('#scene-images img')].every(image=>image.complete && image.naturalWidth>0 && !image.hidden)"
    )
    client.evaluate("new Promise(resolve=>setTimeout(resolve,1100))")
    assert client.evaluate("decodedCameraSteps") == ["Step 0", "Step 1", "Step 2", "Step 3"]
    assert_scene(client, 3)


def test_event_playback_waits_for_real_images_before_advancing(browser, monkeypatch):
    client, episode = browser
    recorded_clock(monkeypatch)
    chunk_recording(episode)
    open_workspace(client, 4)
    client.wait(
        "[...document.querySelectorAll('#scene-images img')].every(image=>image.complete && image.naturalWidth>0)"
    )
    track_decoded_cameras(client)
    original_dispatch = DashboardHandler.dispatch
    image_requested = threading.Event()
    release_images = threading.Event()

    def delayed_images(handler):
        if handler.path.startswith("/api/image?"):
            image_requested.set()
            release_images.wait(timeout=10)
        return original_dispatch(handler)

    monkeypatch.setattr(DashboardHandler, "dispatch", delayed_images)
    try:
        # An offscreen camera must also load: playback is independent of whether
        # the user is currently scrolling the graph or watching the images.
        client.evaluate(
            "document.querySelector('#framework').scrollIntoView({block:'start'}); document.querySelector('#framework-play').click()"
        )
        client.wait("document.querySelector('#scene-step').textContent === 'Step 1'")
        assert image_requested.wait(timeout=2)
        assert client.evaluate(
            "[...document.querySelectorAll('#scene-images img')].some(image=>!image.complete || image.naturalWidth===0)"
        )
        flow = client.evaluate("document.querySelector('#framework-step-title').textContent")
        client.evaluate("new Promise(resolve=>setTimeout(resolve,1500))")
        assert_scene(client, 1)
        assert (
            client.evaluate("document.querySelector('#framework-step-title').textContent") == flow
        )
        assert (
            client.evaluate(
                "document.querySelector('#framework-play').getAttribute('aria-pressed')"
            )
            == "true"
        )
        release_images.set()
        client.wait("decodedCameraSteps.includes('Step 3')")
        assert client.evaluate("decodedCameraSteps") == ["Step 0", "Step 1", "Step 2", "Step 3"]
        client.evaluate("document.querySelector('#scene').scrollIntoView({block:'start'})")
        assert client.evaluate(
            "[...document.querySelectorAll('#scene-images img')].every(image=>image.complete && image.naturalWidth>0 && !image.hidden)"
        )
    finally:
        release_images.set()


def test_framework_camera_alignment_stays_inside_its_trajectory(browser, monkeypatch):
    client, episode = browser
    recorded_clock(monkeypatch)
    observe(episode, 0)
    observe(episode, 10)
    second = episode.experiment.episode("episode_001")
    boundary(second, "policy", "before_first_camera", "no-image", "started")
    observe(second, 0, shade=130)
    boundary(second, "policy", "second_trajectory", "second", "started")
    boundary(episode, "policy", "first_trajectory", "first", "started")
    open_workspace(client, 3)
    seek(client, "frame-seek", 1)
    first_images = camera_sources(client)
    seek(client, "frame-seek", 2)
    second_images = camera_sources(client)

    flow_index(client, "second trajectory", "Started")
    assert_scene(client, 0, second_images)
    assert "Trajectory 2" in client.evaluate(
        "document.querySelector('#frame-select').selectedOptions[0].text"
    )
    flow_index(client, "first trajectory", "Started")
    assert_scene(client, 10, first_images)
    assert "Trajectory 1" in client.evaluate(
        "document.querySelector('#frame-select').selectedOptions[0].text"
    )
    flow_index(client, "before first camera", "Started")
    assert client.evaluate("document.querySelectorAll('#scene-images img').length") == 0
    assert "No observation recorded yet" in client.evaluate(
        "document.querySelector('#scene').textContent"
    )


def test_transition_before_and_after_frames_do_not_share_the_post_action_position(
    browser, monkeypatch
):
    client, episode = browser
    recorded_clock(monkeypatch)
    episode.event(
        "benchmark",
        "robot.transition",
        data={
            key: {
                "step": step,
                "images": {
                    camera: np.full((4, 4, 3), shade + offset, dtype=np.uint8)
                    for camera, offset in [("head", 0), ("left_hand", 20), ("right_hand", 40)]
                },
            }
            for key, step, shade in [("observation", 0, 0), ("next_observation", 10, 100)]
        },
    )
    open_workspace(client, 2)
    assert_scene(client, 0)
    before_images = camera_sources(client)
    transition = flow_index(client, "Recorded robot transition")
    assert_scene(client, 10)
    assert camera_sources(client) != before_images
    seek(client, "frame-seek", 0)
    assert_scene(client, 0, before_images)
    assert int(client.evaluate("document.querySelector('#framework-seek').value")) < transition
    assert_paused(client)


def test_replaced_framework_anchor_with_same_id_repositions_the_camera(browser, monkeypatch):
    client, episode = browser
    start = datetime.now(timezone.utc)
    monkeypatch.setattr("openrsi.runtime.recording.now", lambda: start.isoformat())
    observe(episode, 0)
    monkeypatch.setattr(
        "openrsi.runtime.recording.now", lambda: (start + timedelta(seconds=1)).isoformat()
    )
    observe(episode, 5)
    observe(episode, 9)
    open_workspace(client, 3)
    # Rewritten logs can retain an event ID while replacing its occurrence.
    # Exercise the public scene bridge with fresh objects, as timeline updates do.
    client.evaluate(
        "window.replacementFrames=RoboUseScene.getFrames().sort((a,b)=>a.view.step-b.view.step); "
        "window.replacementAnchor={id:'reused-event', ...replacementFrames[0].event}; "
        "RoboUseScene.setPosition(replacementAnchor)"
    )
    assert_scene(client, 0)
    client.evaluate(
        "window.replacementAnchor={...replacementAnchor, ...replacementFrames[1].event}; "
        "RoboUseScene.setPosition(replacementAnchor)"
    )
    assert_scene(client, 5)
    # Equal timestamps still require the updated sequence to choose Step 9.
    client.evaluate(
        "window.replacementAnchor={...replacementAnchor, sequence:replacementFrames[2].event.sequence}; "
        "RoboUseScene.setPosition(replacementAnchor)"
    )
    assert_scene(client, 9)
    # A timestamp correction must also take effect without an ID/sequence change.
    client.evaluate(
        "window.replacementAnchor={...replacementAnchor, timestamp:replacementFrames[0].event.timestamp}; "
        "RoboUseScene.setPosition(replacementAnchor)"
    )
    assert_scene(client, 0)


def test_long_history_retains_early_flow_and_every_camera_frame(browser, monkeypatch):
    client, episode = browser
    recorded_clock(monkeypatch)
    observe(episode, 0)
    boundary(episode, "policy", "early_prediction", "early", "started")
    boundary(episode, "policy", "early_prediction", "early", "completed")
    for step in range(1, 621):
        observe(episode, step)
    episode.finish("benchmark_terminal")
    episode.experiment.finish("benchmark_terminal")
    open_workspace(client, 621)
    assert_paused(client)
    assert_scene(client, 0)
    assert client.evaluate(
        "[...document.querySelector('#frame-select').options].map(option=>option.text)"
    ) == [f"Step {step}" for step in range(621)]
    assert int(client.evaluate("document.querySelector('#framework-seek').max")) >= 622
    # The early call must remain selectable even after the 600-event reader
    # window and the per-module recent-call window have both rolled over.
    flow_index(client, "early prediction", "Started")
    assert_scene(client, 0)
    seek(client, "frame-seek", 1)
    assert_scene(client, 1)
    assert "Recorded observation" in client.evaluate(
        "document.querySelector('#framework-step-title').textContent"
    )
    first_position = int(client.evaluate("document.querySelector('#framework-seek').value"))
    seek(client, "frame-seek", 620)
    assert_scene(client, 620)
    assert int(client.evaluate("document.querySelector('#framework-seek').value")) > first_position
    seek(client, "frame-seek", 0)
    assert_scene(client, 0)
    assert_paused(client)
