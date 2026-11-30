"""Compose annotation instructions around already loaded example evidence."""

from robouse_rsi.config.memory import defaults


def annotation_prompt(body, *, kind="repair"):
    for key in ("DIAG_PASS", "NOTE_PASS", "NOTE_FAULT", "NOTE_AFTER"):
        body = body.replace("{" + key + "}", "")
    return defaults()["ask_pass" if kind == "pass" else "ask"] + body
