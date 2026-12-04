def validate_recording(settings):
    if not isinstance(settings, dict) or set(settings) - {
        "mode",
        "primary",
        "dataset_root",
        "capture_source",
    }:
        raise ValueError("recording accepts only mode, primary, dataset_root and capture_source")
    if type(settings.get("capture_source", False)) is not bool:
        raise ValueError("recording.capture_source must be a boolean")
    if settings.get("mode", "standard") not in {"standard", "replay", "debug"}:
        raise ValueError("recording.mode must be standard, replay or debug")
    if settings.get("primary", "both") not in {"both", "training", "interactions"}:
        raise ValueError("recording.primary must be both, training or interactions")
    if "dataset_root" in settings and (
        not isinstance(settings["dataset_root"], str) or not settings["dataset_root"].strip()
    ):
        raise ValueError("recording.dataset_root must be a nonempty path")
    return settings.get("mode", "standard")
