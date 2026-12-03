"""Bundled RoboDojo task descriptions and scoring conditions."""

# Adapted from RoboICL (MIT). See licenses/RoboICL-MIT.txt.
import json
from pathlib import Path

from robouse_rsi.config.paths import benchmark_root

TASKS = Path(__file__).with_name("tasks")


def task_names() -> tuple[str, ...]:
    return tuple(sorted(path.stem for path in TASKS.glob("*.json")))


def supported_task(name: object) -> bool:
    return isinstance(name, str) and name in task_names()


def load_task(name: str) -> dict:
    if not supported_task(name):
        raise ValueError(f"Unknown configured RoboDojo task: {name}")
    path = TASKS / f"{name}.json"
    document = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(document, dict):
        raise ValueError(f"Expected a JSON object: {path}")
    return document


def task_source(task: str, variant: str) -> Path:
    if variant not in ("standard", "random"):
        raise ValueError("variant must be standard or random")
    actual = task + ("_random" if variant == "random" else "")
    source = benchmark_root("robodojo") / "task/RoboDojo/tasks" / f"{actual}.py"
    if not source.is_file():
        raise FileNotFoundError(f"RoboDojo has no {variant} implementation for {task}: {source}")
    return source


def task_name(task: str, variant: str) -> str:
    """Return the exact upstream task module name for a configured task."""
    task_source(task, variant)
    return task + ("_random" if variant == "random" else "")


def layout_path(
    data_root: Path, task: str, seed: int, layout: int, variant: str = "standard"
) -> Path:
    """Resolve one exact public layout without scanning or renumbering files."""
    if type(seed) is not int or seed < 0 or type(layout) is not int or layout < 0:
        raise ValueError("seed and layout must be nonnegative integers")
    actual = task_name(task, variant)
    return (
        Path(data_root)
        / "Assets/Eval_Layout/RoboDojo/arx_x5"
        / str(seed)
        / f"{actual}_{layout}.json"
    )


def render_official_task_prompt(task_config: dict) -> tuple[str, str, str]:
    document = task_config.get("official_task_documentation")
    if not isinstance(document, dict):
        raise ValueError("Task config must include official_task_documentation")
    for field in ("version", "source", "description"):
        if not isinstance(document.get(field), str) or not document[field].strip():
            raise ValueError(f"official_task_documentation.{field} must be non-empty")
    scoring = document.get("scoring")
    if not isinstance(scoring, list) or not scoring:
        raise ValueError("official_task_documentation.scoring must be non-empty")
    score_lines = []
    for row in scoring:
        if not isinstance(row, dict) or set(row) != {"score", "condition"}:
            raise ValueError("Each scoring row must contain score and condition")
        score_lines.append(f"- Score {row['score']}: {row['condition']}")
    sections = [f"OFFICIAL DESCRIPTION:\n{document['description'].strip()}"]
    if document.get("comment"):
        sections.append(f"OFFICIAL COMMENT:\n{document['comment'].strip()}")
    sections.append("OFFICIAL SCORING:\n" + "\n".join(score_lines))
    return document["version"], document["source"], "\n\n".join(sections)
