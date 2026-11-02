"""Success rates for saved paired control/treatment trials."""

from pathlib import Path

from openrsi.analysis.records import read_rows


def summarize(root: Path, run: str = "*") -> list[str]:
    if "/" in run or "\\" in run:
        raise ValueError("Expected a run name or glob, not a path")
    pattern = f"runs_{run}_*/results.jsonl"
    lines = []
    for path in sorted(Path(root).glob(pattern)):
        rows = read_rows(path, live=True)
        parts = [f"{len(rows)} episodes"]
        for key, label in (("control_success", "control"), ("treatment_success", "treatment")):
            values = [bool(row[key]) for row in rows if row.get(key) is not None]
            if values:
                parts.append(
                    f"{label} {100 * sum(values) / len(values):.1f}% ({sum(values)}/{len(values)})"
                )
        lines.append(f"{path.parent.name.removeprefix('runs_'):32s} " + " | ".join(parts))
    return lines or [f"no results yet ({Path(root) / pattern})"]
