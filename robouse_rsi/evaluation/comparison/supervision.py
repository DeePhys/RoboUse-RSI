"""Compare canonical RoboUse-RSI run outcomes without a second transcript reader."""

import html
import json
from pathlib import Path

from robouse_rsi.core.recording.format import LAYOUT
from robouse_rsi.evaluation.records.interaction_records import read_episode_events


def summarize(directory):
    root = Path(directory).resolve()
    manifest = json.loads((root / "manifest.json").read_text())
    result = json.loads((root / "result.json").read_text())
    counts = {"screen": 0, "judge": 0, "planner": 0, "interventions": 0}
    for episode in manifest["episodes"]:
        for row in read_episode_events(root / "episodes" / episode, storage=LAYOUT):
            if row["category"] == "llm" and row["event"] == "call.completed":
                role = row.get("role")
                if role in counts:
                    counts[role] += 1
            if row["event"] == "repair":
                counts["interventions"] += 1
    return {
        "name": manifest["name"],
        "directory": str(root),
        "execution": result["execution"],
        "task": result["task"],
        "metrics": result.get("metrics", {}),
        "calls": counts,
    }


def write_dashboard(manifest, output=None):
    """Read {runs: [path, ...]}; detailed interactions remain in the shared UI."""
    manifest = Path(manifest).resolve()
    spec = json.loads(manifest.read_text())
    runs = spec.get("runs")
    if not isinstance(runs, list) or not runs:
        raise ValueError("comparison manifest requires a nonempty runs list")
    rows = [summarize(manifest.parent / path) for path in runs]
    cells = []
    for row in rows:
        values = [
            row["name"],
            row["execution"]["status"],
            row["task"]["success"],
            row["calls"]["planner"],
            row["calls"]["screen"],
            row["calls"]["judge"],
            row["calls"]["interventions"],
        ]
        cells.append(
            "<tr>" + "".join(f"<td>{html.escape(str(value))}</td>" for value in values) + "</tr>"
        )
    output = Path(output).resolve() if output else manifest.with_suffix(".html")
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        "<!doctype html><meta charset='utf-8'><title>RoboUse-RSI experiment comparison</title>"
        "<style>body{font:16px sans-serif;margin:3rem}td,th{padding:12px;border-bottom:1px solid #ddd}</style>"
        "<h1>RoboUse-RSI experiment comparison</h1><p>Detailed conversations, images and robot transitions: "
        "open the same runs with <code>python -m robouse_rsi ui</code>.</p>"
        "<table><thead><tr>"
        + "".join(
            f"<th>{name}</th>"
            for name in (
                "Experiment",
                "Execution",
                "Task success",
                "Planner",
                "Screen",
                "Judge",
                "Interventions",
            )
        )
        + "</tr></thead><tbody>"
        + "".join(cells)
        + "</tbody></table>"
    )
    return output
