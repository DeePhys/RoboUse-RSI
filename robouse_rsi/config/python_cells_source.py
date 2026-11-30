"""Provenance of the owned Python-cell baseline; no external method checkout."""

COMMIT = "a8ed9fab9084c971d684136faf6d21e1afabd5b0"
URL = "https://github.com/DAGroup-PKU/PyRUA-Lean"
ROBOT = "robodojo_xpl_rgb"


def verify_source():
    return {"url": URL, "commit": COMMIT, "implementation": "robouse_rsi"}
