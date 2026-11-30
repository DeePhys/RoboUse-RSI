"""Arrange screening evidence; callers own model connections and detection rules."""

import base64

from robouse_rsi.config.detection import ScreeningSettings, defaults


def system_prompt(family=""):
    return defaults()["prompts"]["dual_arm" if family in ("robodojo", "robotwin") else "screen"]


def screen_messages(
    image_bytes,
    telemetry_text,
    task,
    prev_verdicts=None,
    *,
    family="",
    mime=None,
    settings=ScreeningSettings(),
):
    hist = ""
    if prev_verdicts:
        hist = (
            "\nPrevious windows (this episode): "
            + ", ".join("CHECK" if v else "FINE" for v in prev_verdicts[-4:])
            + "\n"
        )
    mime = mime or ("image/png" if image_bytes[:8] == b"\x89PNG\r\n\x1a\n" else "image/jpeg")
    img = base64.b64encode(image_bytes).decode()
    return [
        {"role": "system", "content": system_prompt(family)},
        {
            "role": "user",
            "content": [
                {"type": "image_url", "image_url": {"url": f"data:{mime};base64,{img}"}},
                {
                    "type": "text",
                    "text": f"Task: {task}\n{hist}\n{telemetry_text[: settings.telemetry_chars]}\n\nRISK and WHY:",
                },
            ],
        },
    ]
