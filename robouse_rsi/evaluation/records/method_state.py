"""Read method progress products without importing execution code."""

from robouse_rsi.evaluation.records.live import contained, read_json


def method_state(root, manifest, episode=None):
    episodes = manifest.get("episodes", [])
    if episode and episode not in episodes:
        raise ValueError("Unknown episode")
    selected = episode or (episodes[-1] if episodes else None)
    if selected is None:
        return {}
    base = contained(root, "episodes/" + selected)
    return {
        "episode": selected,
        "emerge": read_json(contained(base, "method-state/emerge/view.json")),
        "code_session": read_json(contained(base, "programs/session-state.json")),
    }
