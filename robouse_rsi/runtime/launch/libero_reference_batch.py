"""Resume fixed task/seed shards without replacing failed policy outcomes."""

import copy
import fcntl
import json
import traceback
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from robouse_rsi.runtime.launch import libero_reference as libero


def write_json(path: Path, value: dict) -> None:
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(value, indent=2) + "\n")
    temporary.replace(path)


def case_plan(args) -> list[tuple[int, int]]:
    if args.seed < 0 or args.seed_count <= 0 or args.attempts <= 0:
        raise ValueError("batch requires nonnegative seed and positive seed-count/attempts")
    if args.shard_count <= 0 or not 0 <= args.shard_index < args.shard_count:
        raise ValueError("batch requires 0 <= shard-index < shard-count")
    cases = [
        (task, seed) for seed in range(args.seed, args.seed + args.seed_count) for task in range(10)
    ]
    return [
        case
        for index, case in enumerate(cases)
        if (index + case[1] - args.seed) % args.shard_count == args.shard_index
    ]


def completed_attempt(directory: Path, args, task: int, seed: int) -> dict | None:
    record = directory / "baseline.json"
    if not record.is_file():
        return None
    try:
        receipt = json.loads(record.read_text())
    except json.JSONDecodeError:
        # A process interrupted during its receipt write has no completed verdict to reuse.
        return None
    if receipt.get("returncode") != 0 or "native_result" not in receipt:
        return None
    if receipt.get("sources") != libero.specification()["sources"]:
        raise ValueError(f"Attempt has different source versions: {directory}")
    result = libero.native_result(directory, args.method, task=task, seed=seed)
    if result != receipt["native_result"]:
        raise ValueError(f"Native result changed since the attempt completed: {directory}")
    return {"task": task, "seed": seed, "attempt": directory.name, **result}


def run_case(args, task: int, seed: int) -> dict:
    case = args.output / f"task-{task:02d}-seed-{seed:03d}"
    case.mkdir(exist_ok=True)
    attempts = sorted(case.glob("attempt-*"))
    for directory in attempts:
        result = completed_attempt(directory, args, task, seed)
        if result is not None:
            return result
    dispatched = [int(path.stem.removeprefix("dispatch-")) for path in case.glob("dispatch-*.log")]
    next_index = max([len(attempts), *dispatched], default=0)
    for index in range(next_index, args.attempts):
        child = copy.deepcopy(args)
        child.action, child.task, child.seed = "run", task, seed
        child.output = case / f"attempt-{index + 1:03d}"
        with (case / f"dispatch-{index + 1:03d}.log").open("w") as log:
            with redirect_stdout(log), redirect_stderr(log):
                try:
                    code = libero.execute(child)
                    if code == 0:
                        result = completed_attempt(child.output, args, task, seed)
                        if result is not None:
                            return result
                except Exception:
                    traceback.print_exc()
    raise RuntimeError(f"Infrastructure did not complete task={task}, seed={seed}; inspect {case}")


def run_batch(args) -> int:
    """Own one sequential worker; run separate shards for parallel execution."""
    cases = case_plan(args)
    # Validate every ordinary run option before creating a batch directory or starting a service.
    probe = copy.deepcopy(args)
    probe.action, probe.dry_run = "run", True
    libero.execute(probe)
    args.output = args.output.absolute()
    settings = {
        key: str(value) if isinstance(value, Path) else value for key, value in vars(args).items()
    }
    settings.pop("dry_run")
    plan = {
        "settings": settings,
        "sources": libero.verify(args.root),
        "sim_env_sha256": libero.digest(args.sim_env) if args.sim_env else None,
        "cases": cases,
    }
    # JSON normalizes tuples before comparison on resume.
    plan = json.loads(json.dumps(plan))
    if args.dry_run:
        print(json.dumps(plan, indent=2))
        return 0
    args.output.mkdir(parents=True, exist_ok=True)
    with (args.output / "worker.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise ValueError(f"Batch worker already running in {args.output}") from exc
        record = args.output / "plan.json"
        if record.exists():
            if json.loads(record.read_text()) != plan:
                raise ValueError("Batch configuration changed; use a new output directory")
        else:
            write_json(record, plan)
        summary = {
            "method": args.method,
            "expected": len(cases),
            "completed": [],
            "status": "running",
        }
        try:
            for task, seed in cases:
                result = run_case(args, task, seed)
                summary["completed"].append(result)
                summary["successes"] = sum(row["success"] for row in summary["completed"])
                write_json(args.output / "summary.json", summary)
                print(
                    f"{args.method} {len(summary['completed'])}/{len(cases)} task={task} seed={seed} success={result['success']}",
                    flush=True,
                )
            summary["status"] = "complete"
            return 0
        except BaseException as exc:
            summary["status"] = "interrupted"
            summary["error_type"] = type(exc).__name__
            raise
        finally:
            write_json(args.output / "summary.json", summary)
