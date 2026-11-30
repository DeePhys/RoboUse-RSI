"""Success rates for saved paired control/treatment trials."""

from pathlib import Path

from robouse_rsi.evaluation.records.records import read_rows


def summarize(root: Path, run: str = "*") -> list[str]:
    if "/" in run or "\\" in run:
        raise ValueError("Expected a run name or glob, not a path")
    pattern = f"{run}/*/results.jsonl"
    lines = []
    root = Path(root)
    paths = set(root.glob(pattern))
    paths.update(root.glob(f"*/{run}/results.jsonl"))
    for path in sorted(paths):
        rows = read_rows(path, live=True)
        parts = [f"{len(rows)} episodes"]
        for key, label in (("control_success", "control"), ("treatment_success", "treatment")):
            values = [bool(row[key]) for row in rows if row.get(key) is not None]
            if values:
                parts.append(
                    f"{label} {100 * sum(values) / len(values):.1f}% ({sum(values)}/{len(values)})"
                )
        label = path.parent.relative_to(root).as_posix()
        lines.append(f"{label:32s} " + " | ".join(parts))
    return lines or [f"no results yet ({Path(root) / pattern})"]
