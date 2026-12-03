"""Batch coverage, resumability and the distinction between task and infrastructure failures."""

import argparse
import json

import pytest

from robouse_rsi.runtime.launch import libero_reference as libero
from robouse_rsi.runtime.launch import libero_reference_batch as libero_batch


def options(tmp_path, **changes):
    values = {
        "root": tmp_path / "sources",
        "output": tmp_path / "batch",
        "method": "pyrualean",
        "action": "batch",
        "task": 0,
        "seed": 0,
        "seed_count": 25,
        "shard_index": 0,
        "shard_count": 1,
        "attempts": 3,
        "dry_run": False,
        "sim_env": None,
    }
    values.update(changes)
    return argparse.Namespace(**values)


@pytest.fixture
def runtime(monkeypatch):
    calls = []

    def execute(args):
        if args.dry_run:
            return 0
        calls.append((args.task, args.seed))
        episode = args.output / "episode"
        episode.mkdir(parents=True)
        (episode / "result.json").write_text(
            json.dumps(
                {
                    "status": "completed",
                    "suite": "libero_10_swap",
                    "task": args.task,
                    "seed": args.seed,
                    "environment_success": False,
                }
            )
        )
        native = libero.native_result(args.output, args.method, task=args.task, seed=args.seed)
        (args.output / "baseline.json").write_text(
            json.dumps(
                {
                    "returncode": 0,
                    "sources": libero.specification()["sources"],
                    "native_result": native,
                }
            )
        )
        return 0

    monkeypatch.setattr(libero, "verify", lambda _: libero.specification())
    monkeypatch.setattr(libero, "execute", execute)
    return calls


def test_five_shards_cover_exactly_250_distinct_cases(tmp_path):
    shards = [
        libero_batch.case_plan(options(tmp_path, shard_count=5, shard_index=i)) for i in range(5)
    ]
    cases = [case for shard in shards for case in shard]
    assert len(cases) == len(set(cases)) == 250
    assert {seed for _, seed in cases} == set(range(25))
    assert all(sum(task == i for task, _ in cases) == 25 for i in range(10))


def test_ten_shards_mix_tasks_to_avoid_a_slow_task_blocking_one_worker(tmp_path):
    for index in range(10):
        cases = libero_batch.case_plan(options(tmp_path, shard_count=10, shard_index=index))
        assert len(cases) == 25
        assert {task for task, _ in cases} == set(range(10))
        assert all(2 <= sum(task == i for task, _ in cases) <= 3 for i in range(10))


def test_resume_preserves_failed_policy_outcomes_without_retry(tmp_path, runtime):
    args = options(tmp_path, seed_count=1)
    assert libero_batch.run_batch(args) == 0
    assert len(runtime) == 10
    assert libero_batch.run_batch(args) == 0
    assert len(runtime) == 10
    summary = json.loads((args.output / "summary.json").read_text())
    assert summary["status"] == "complete"
    assert len(summary["completed"]) == 10
    assert summary["successes"] == 0


def test_infrastructure_retry_keeps_separate_attempts(tmp_path, runtime, monkeypatch):
    execute = libero.execute
    failures = []

    def flaky(args):
        if not args.dry_run and len(failures) < 2:
            args.output.mkdir()
            failures.append(args.output)
            raise OSError("gateway unavailable")
        return execute(args)

    monkeypatch.setattr(libero, "execute", flaky)
    args = options(tmp_path, seed_count=1, shard_count=10)
    assert libero_batch.run_batch(args) == 0
    assert len(failures) == 2
    assert len(runtime) == 1
    assert len(list(args.output.glob("*/attempt-*"))) == 3


def test_configuration_or_environment_change_cannot_resume(tmp_path, runtime):
    env_file = tmp_path / "env.sh"
    env_file.write_text("export MUJOCO_GL=egl\n")
    args = options(tmp_path, seed_count=1, sim_env=env_file)
    libero_batch.run_batch(args)
    args.seed_count = 2
    with pytest.raises(ValueError, match="configuration changed"):
        libero_batch.run_batch(args)
    args.seed_count = 1
    env_file.write_text("export MUJOCO_GL=glx\n")
    with pytest.raises(ValueError, match="configuration changed"):
        libero_batch.run_batch(args)
    assert len(runtime) == 10


def test_exhausted_infrastructure_attempts_do_not_become_task_failures(
    tmp_path, runtime, monkeypatch
):
    def broken(args):
        if args.dry_run:
            return 0
        args.output.mkdir()
        return 2

    monkeypatch.setattr(libero, "execute", broken)
    args = options(tmp_path, seed_count=1)
    with pytest.raises(RuntimeError, match="Infrastructure did not complete"):
        libero_batch.run_batch(args)
    summary = json.loads((args.output / "summary.json").read_text())
    assert summary["completed"] == []
    assert summary["status"] == "interrupted"
    assert len(list(args.output.glob("*/attempt-*"))) == 3


def test_dry_run_does_not_create_output(tmp_path, runtime):
    args = options(tmp_path, dry_run=True)
    assert libero_batch.run_batch(args) == 0
    assert not args.output.exists()
    assert runtime == []


def test_partial_receipt_is_retained_and_retried(tmp_path, runtime):
    args = options(tmp_path, seed_count=1, shard_count=10)
    case = args.output / "task-00-seed-000"
    attempt = case / "attempt-001"
    attempt.mkdir(parents=True)
    (attempt / "baseline.json").write_text('{"returncode":')
    (case / "dispatch-001.log").write_text("interrupted\n")
    assert libero_batch.run_batch(args) == 0
    assert len(runtime) == 1
    assert (attempt / "baseline.json").read_text() == '{"returncode":'
    assert (case / "attempt-002/baseline.json").is_file()


def test_prelaunch_errors_are_not_retried_again_on_resume(tmp_path, runtime, monkeypatch):
    def broken(args):
        if not args.dry_run:
            runtime.append((args.task, args.seed))
            raise OSError("interpreter unavailable")
        return 0

    monkeypatch.setattr(libero, "execute", broken)
    args = options(tmp_path, seed_count=1)
    for _ in range(2):
        with pytest.raises(RuntimeError, match="Infrastructure did not complete"):
            libero_batch.run_batch(args)
    assert len(runtime) == 3
    assert len(list(args.output.glob("*/dispatch-*.log"))) == 3
