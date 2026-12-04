"""Export ordered programs/public feedback for the full-history control condition.

No model messages, private simulator state, depth or calibration are exported.
The caller chooses a finished Playground and records the resulting file checksum.
"""

import json
from pathlib import Path

from robouse_rsi.evaluation.records.experiments import events, resolve_artifact
from robouse_rsi.utils.hashing import file_sha256
from robouse_rsi.utils.image.encoding import image_url
from robouse_rsi.utils.json_io import atomic_json
from robouse_rsi.utils.serialization import plain


def export_public_history(run, destination, *, episode="episode_000"):
    import yaml

    root = Path(run).resolve()
    config = yaml.safe_load((root / "config.yaml").read_text(encoding="utf-8"))
    if config.get("run", config).get("code_session", {}).get("phase") != "playground":
        raise ValueError("Public practice history must come from a Playground")
    manifest = json.loads((root / "manifest.json").read_text())
    if episode not in manifest["episodes"]:
        raise ValueError("Unknown episode")
    if json.loads((root / "result.json").read_text())["execution"]["status"] == "running":
        raise ValueError("Export only a finished Playground")
    rows = events(root, episode_id=episode)
    interactions = []
    for row in rows:
        if row["event"] == "memory.appended":
            data = resolve_artifact(root, row["data"])
            interaction = data["interaction"]
            if interaction["call"]["name"] == "python.execute":
                interactions.append(interaction)
    submissions = []
    programs = root / "episodes" / episode / "programs"
    for index, path in enumerate(sorted(programs.glob("code-*.py"))):
        feedback = json.loads(path.with_suffix(".json").read_text())
        entry = {
            "program": path.read_text(encoding="utf-8"),
            "version": path.name,
            "feedback": {
                k: feedback[k]
                for k in ("ok", "stdout", "stderr", "budget", "calls", "reason", "solution")
                if k in feedback
            },
        }
        if index >= len(interactions):
            raise ValueError("Missing public feedback for a submitted program")
        interaction = interactions[index]
        if interaction["call"]["arguments"]["code"] != entry["program"]:
            raise ValueError("Program version and execution evidence differ")
        for key in ("before", "after"):
            observation = interaction[key]
            entry["observation_" + key] = {
                "instruction": observation["instruction"],
                "step": observation["step"],
                "robot_state": observation["robot_state"],
                "images": {k: image_url(v) for k, v in observation["images"].items()},
            }
        submissions.append(entry)
    value = {
        "protocol": "embodied-evo-public-history-v1",
        "source_run": str(root),
        "episode": episode,
        "submissions": submissions,
    }
    atomic_json(destination, plain(value))
    return {
        "path": str(Path(destination).resolve()),
        "sha256": file_sha256(destination),
        "submissions": len(submissions),
    }
