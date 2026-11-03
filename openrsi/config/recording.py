"""Validate experiment recording independently of runtime storage."""


def validate_recording(settings):
    if not isinstance(settings, dict) or set(settings) - {"mode"}:
        raise ValueError("recording accepts only mode")
    if settings.get("mode", "standard") not in {"standard", "replay", "debug"}:
        raise ValueError("recording.mode must be standard, replay or debug")
    return settings.get("mode", "standard")
