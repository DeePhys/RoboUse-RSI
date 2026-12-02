"""Display provenance derived from recorded requests, without changing model input."""

import json
import re
from collections import Counter
from pathlib import PurePath


def _integer(value, minimum=0):
    return value if type(value) is int and value >= minimum else None


def _turn(sources):
    started = [
        row["data"]
        for row in sources
        if row.get("event") == "call.started" and isinstance(row.get("data"), dict)
    ]
    explicit = {
        value
        for data in started
        for key in ("turn", "request_number")
        if (value := _integer(data.get(key), 1)) is not None
    }
    if explicit:
        return next(iter(explicit)) if len(explicit) == 1 else None
    recorded = set()
    for data in started:
        if data.get("adapter") != "codex_actions":
            continue
        options = data.get("options")
        directory = options.get("directory") if isinstance(options, dict) else None
        if isinstance(directory, str):
            match = re.fullmatch(r"request-(\d+)-[\w-]+", PurePath(directory).name)
            if match and int(match[1]) > 0:
                recorded.add(int(match[1]))
    return next(iter(recorded)) if len(recorded) == 1 else None


def _images(value):
    """Keep attachment occurrences, including repeated references in a request."""
    if isinstance(value, dict):
        if "artifact_ref" in value:
            path = value.get("artifact_ref", "")
            if isinstance(path, str) and (
                PurePath(path).suffix.lower() in {".png", ".jpg", ".jpeg", ".webp"}
                or str(value.get("header", "")).startswith("data:image/")
            ):
                yield value
            return
        if value.get("type") == "image" and isinstance(value.get("data"), dict):
            if value["data"].get("artifact_ref"):
                yield value["data"]
            return
        for key, child in value.items():
            if key not in {"settings", "schema", "tools"}:
                yield from _images(child)
    elif isinstance(value, list):
        for child in value:
            yield from _images(child)


def _messages(value):
    if isinstance(value, list):
        return value
    if isinstance(value, dict):
        for key in ("messages", "input"):
            if isinstance(value.get(key), list):
                return value[key]
    return []


def _observation(part, episode_id):
    if not isinstance(part, dict) or part.get("type") not in ("text", "input_text"):
        return None
    try:
        data = json.loads(part.get("text", ""))
    except (ValueError, TypeError):
        return None
    if not isinstance(data, dict) or "observation_step" not in data:
        return None
    step = _integer(data["observation_step"])
    source = data.get("source")
    if isinstance(source, str) and source in {"LIVE", "TEST_RUNTIME"}:
        source = "LIVE"
    elif source == "TRAIN":
        source = "TRAIN"
    elif source is None and isinstance(data.get("robot_state"), dict):
        # The ICL LIVE observation schema omits source; arbitrary attached images do not.
        source = "LIVE"
    else:
        source = "unknown"
    result = {"source": source, "step": step, "current": False}
    recorded_episode = data.get("episode_id")
    if isinstance(recorded_episode, str):
        result["episode_id"] = recorded_episode
    elif source == "LIVE" and episode_id is not None:
        result["episode_id"] = episode_id
    return result


def _structured_images(value, episode_id):
    found = []
    latest_step = None
    latest_group = None
    observation_group = 0
    for message in _messages(value):
        if not isinstance(message, dict):
            continue
        parts = message.get("content", [])
        if not isinstance(parts, list):
            continue
        context, group = None, None
        for part in parts:
            observation = _observation(part, episode_id)
            if observation is not None:
                context = observation
                observation_group += 1
                group = observation_group
                if context["source"] == "LIVE" and context["step"] is not None:
                    latest_step, latest_group = context["step"], group
            if isinstance(part, dict) and str(part.get("text", "")).startswith("<OBSERVATION_END"):
                context, group = None, None
            for ref in _images(part):
                found.append(
                    {
                        "reference": ref,
                        **(context or {"source": "unknown", "step": None, "current": False}),
                        "_group": group,
                    }
                )
    for entry in found:
        group = entry.pop("_group")
        entry["current"] = (
            entry["source"] == "LIVE" and latest_group is not None and group == latest_group
        )
    return found, latest_step


def _identity(reference):
    path, digest = reference.get("artifact_ref"), reference.get("sha256")
    if not isinstance(path, str) or (digest is not None and not isinstance(digest, str)):
        return None
    return path, digest


def _provenance(entry):
    return entry["source"], entry["step"], entry["current"], entry.get("episode_id")


def _match_images(public_images, structured):
    remaining = list(structured)
    counts = Counter(_identity(ref) for ref in public_images)
    found = []
    for ref in public_images:
        identity = _identity(ref)
        candidates = [
            entry
            for entry in remaining
            if identity is not None and _identity(entry["reference"]) == identity
        ]
        exact = bool(candidates)
        if not candidates and identity is not None and ref.get("sha256"):
            candidates = [
                entry for entry in remaining if entry["reference"].get("sha256") == ref["sha256"]
            ]
        # Equal-byte TRAIN and LIVE images need occurrence evidence. A deduplicated
        # or mismatched public list must not silently inherit the wrong source.
        ordered = exact and len(candidates) == counts[identity]
        unambiguous = len({_provenance(entry) for entry in candidates}) == 1
        if candidates and (ordered or unambiguous):
            entry = candidates[0]
            remaining.remove(entry)
            found.append({**entry, "reference": ref})
        else:
            found.append({"reference": ref, "source": "unknown", "step": None, "current": False})
        counts[identity] -= 1
    return found


def interaction_context(item):
    """Return UI-only labels for the original, public input attachment order."""
    interaction = item["interaction"]
    structured, step = _structured_images(interaction.get("adapter_input"), item.get("episode_id"))
    if not structured:
        structured, public_step = _structured_images(
            interaction.get("input"), item.get("episode_id")
        )
        if step is None:
            step = public_step
    public_images = list(_images(interaction.get("input")))
    return {
        "turn": _turn(
            [
                row
                for row in interaction.get("sources", [])
                if row.get("operation_id") == item.get("operation_id")
                and row.get("episode_id") == item.get("episode_id")
            ]
        ),
        "step": step,
        "input_image_context": _match_images(public_images, structured),
    }
