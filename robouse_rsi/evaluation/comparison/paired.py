"""Success rates for saved paired control/treatment trials."""

from pathlib import Path

from robouse_rsi.evaluation.records.records import read_rows


def _rate(successes: int, scored: int) -> str:
    return f"{100 * successes / scored:.1f}% ({successes}/{scored})"


def _outcome(row: dict, key: str) -> bool | None:
    value = row.get(key)
    if value is None or isinstance(value, bool):
        return value
    if isinstance(value, int) and value in (0, 1):
        return bool(value)
    raise ValueError(f"Expected a boolean, 0/1 or null for {key}, got {value!r}")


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
        pairs = []
        for row in rows:
            pairs.append((_outcome(row, "control_success"), _outcome(row, "treatment_success")))
        for index, label in enumerate(("control", "treatment")):
            scored = [pair[index] for pair in pairs if pair[index] is not None]
            if scored:
                parts.append(f"{label} {_rate(sum(scored), len(scored))}")

        complete = [(c, t) for c, t in pairs if c is not None and t is not None]
        count = len(complete)
        parts.append(f"paired {count}/{len(rows)}")
        if complete:
            parts.extend(
                (
                    f"paired control {_rate(sum(c for c, _ in complete), count)}",
                    f"paired treatment {_rate(sum(t for _, t in complete), count)}",
                    f"gains {sum(t and not c for c, t in complete)}",
                    f"losses {sum(c and not t for c, t in complete)}",
                )
            )
        label = path.parent.relative_to(root).as_posix()
        lines.append(f"{label:32s} " + " | ".join(parts))
    return lines or [f"no results yet ({Path(root) / pattern})"]
