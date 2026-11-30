"""Camera history remains seekable after the activity log window rolls over."""

import numpy as np
import pytest
from test_ui_browser import browser as browser


@pytest.mark.parametrize("route", ["/", "/ui4/"])
def test_camera_timeline_keeps_early_steps_after_loading_long_history(browser, route):
    client, episode = browser
    if route != "/":
        client.evaluate(f"location.href = '{route}?run=run'")
        client.wait(
            f"location.pathname === '{route}' && typeof state !== 'undefined' && "
            "state.key === 'run' && state.cursor !== ''"
        )

    pixels = np.zeros((4, 4, 3), dtype=np.uint8)

    def observe(step):
        episode.event(
            "benchmark",
            "robot.transition",
            data={"observation": {"step": step, "images": {"head": pixels}}},
        )

    observe(0)
    client.wait("$('scene-step').textContent === 'Step 0'")
    for step in range(1, 1301):
        observe(step)
    client.wait("[...viewState.observations.values()].some(frame => frame.view.step === 1300)")

    # Step 0 used to remain pinned while steps 1–801 were evicted, making the
    # dropdown and slider jump directly from Step 0 to Step 802.
    assert client.evaluate("$('scene-step').textContent") == "Step 0"
    assert client.evaluate("viewState.latest") is False
    assert client.evaluate("[...$('frame-select').options].map(option => option.text)") == [
        f"Step {step}" for step in range(1301)
    ]
    assert client.evaluate("$('frame-seek').max") == "1300"
    client.evaluate("$('next-frame').click()")
    assert client.evaluate("$('scene-step').textContent") == "Step 1"
    assert client.evaluate("$('frame-seek').value") == "1"

    client.evaluate(
        "$('frame-seek').value = 802; $('frame-seek').dispatchEvent(new Event('input'))"
    )
    assert client.evaluate("$('scene-step').textContent") == "Step 802"
    assert client.evaluate("$('frame-select').selectedIndex") == 802
    observe(1301)
    client.wait("$('frame-seek').max === '1301'")
    assert client.evaluate("$('scene-step').textContent") == "Step 802"
    client.evaluate("$('frame-seek').value = 0; $('frame-seek').dispatchEvent(new Event('input'))")
    assert client.evaluate("$('scene-step').textContent") == "Step 0"
    assert client.evaluate("$('frame-select').options[1].text") == "Step 1"
