"""Translate code-session phase settings to runtime permissions."""


def code_session_options(settings):
    """Translate method stages to explicit runtime and storage permissions."""
    options = dict(settings)
    phase = options.pop("phase")
    if phase not in ("playground", "test"):
        raise ValueError("phase must be playground or test")
    options.update(
        knowledge_access="write" if phase == "playground" else "read",
        allow_reset=phase == "playground",
    )
    return options
