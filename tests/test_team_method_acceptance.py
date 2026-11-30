"""Team capability probes. CPU fixtures only; never native benchmark evidence."""

import pytest
from external_assets import asset_file
from test_native_methods import Robot, context, session

from robouse_rsi.execution.code.session import PersistentCodeSession


@pytest.mark.parametrize("method", ["emerge", "embodied_evo"])
def test_native_preview_needs_no_simulator_and_checks_operations(method, tmp_path, capsys):
    import json
    import sys
    from types import SimpleNamespace

    from robouse_rsi.orchestration.assembly.agent import run_from_options

    cfg = json.loads(asset_file(f"robouse_rsi/config/{method}.example.json").read_text())
    cfg["services"]["environment"] = {"adapter": "attached_benchmark", "settings": {}}
    path = tmp_path / "config.json"
    path.write_text(json.dumps(cfg))
    args = SimpleNamespace(config=path, output=tmp_path / "unused", dry_run=True)
    assert run_from_options(args) == 0
    assert json.loads(capsys.readouterr().out)["execution"] == "not_started"
    assert "isaacsim" not in sys.modules
    assert not args.output.exists()
    cfg["bindings"]["environment"]["operations"].append("invalid_native_operation")
    path.write_text(json.dumps(cfg))
    with pytest.raises(ValueError, match="unsupported operations"):
        run_from_options(args)
    args.dry_run = False
    with pytest.raises(ValueError, match="unknown service adapter: attached_benchmark"):
        run_from_options(args)


def test_partial_code_failure_preserves_actions_and_variables(tmp_path):
    code = session(tmp_path)
    try:
        failed = code.execute(
            {"code": "marker=17\nstep({'value':[0]})\nraise ValueError('after physical action')"},
            context(code.robot),
        )
        assert failed.status == "error" and failed.executed_steps == 1
        assert code.robot.observe().step == 1
        continued = code.execute(
            {"code": "print(marker,get_observation()['step'])\nstep({'value':[0]})"},
            context(code.robot),
        )
        assert continued.executed_steps == 1 and "17 1" in continued.data["stdout"]
        assert code.robot.observe().step == 2
        assert len(list((tmp_path / "programs").glob("*.py"))) == 2
    finally:
        code.close()


def test_verified_local_skill_survives_failed_task_into_two_fresh_tests(tmp_path):
    playground = session(tmp_path / "playground")
    helper = "def advance():\n    step({'value':[0]})\n"
    try:
        receipt = playground.execute({"code": helper + "advance()"}, context(playground.robot))
        assert receipt.status == "completed" and receipt.executed_steps == 1
        failure = playground.execute(
            {"code": "raise RuntimeError('whole task remains unsolved')"}, context(playground.robot)
        )
        assert failure.status == "error"
        playground.knowledge.write("skills/advance.py", helper)
        playground.knowledge.write(
            "lessons/advance.md",
            "CPU fixture only: advance executed one control. Whole-task success unproven. "
            "Use only with compatible native action schema; inspect fresh feedback after failure.",
        )
        playground.knowledge.freeze()
        frozen = tmp_path / "playground/frozen"
        original = (frozen / "knowledge.json").read_bytes()
    finally:
        playground.close()
    for index in range(2):
        trial = PersistentCodeSession(
            Robot(),
            tmp_path / f"test-{index}/programs",
            knowledge_access="read",
            knowledge_root=str(tmp_path / f"test-{index}/knowledge"),
            frozen_root=str(frozen),
        )
        try:
            assert trial.robot.observe().step == 0
            source = trial.knowledge.files()["skills/advance.py"]
            result = trial.execute(
                {
                    "code": "assert 'private_marker' not in globals()\n"
                    + source
                    + "advance()\nprivate_marker=41"
                },
                context(trial.robot),
            )
            assert result.status == "completed" and result.executed_steps == 1
            assert trial.execute({"code": "reset()"}, context(trial.robot)).status == "error"
            with pytest.raises(PermissionError):
                trial.knowledge.write("lessons/cross-test.md", "forbidden")
            assert (frozen / "knowledge.json").read_bytes() == original
        finally:
            trial.close()


def test_every_control_before_and_after_code_error_has_video_and_action(tmp_path, monkeypatch):
    import json

    import numpy as np
    from acceptance_records import check_products
    from test_native_methods_recording import Scene, call, finish

    from robouse_rsi.config.agent import validate_config
    from robouse_rsi.core.services import BaseAdapter
    from robouse_rsi.integrations.benchmarks.libero_standard import StandardLiberoCodec
    from robouse_rsi.integrations.benchmarks.protocol import BenchmarkSession
    from robouse_rsi.orchestration.assembly.agent import execute_agent
    from robouse_rsi.runtime.services import ServiceRuntime, builtin_registry

    scene = Scene()
    monkeypatch.setattr(
        "robouse_rsi.integrations.benchmarks.loading.load_benchmark",
        lambda *a, **k: BenchmarkSession("libero", scene, StandardLiberoCodec()),
    )
    cfg = json.loads(asset_file("robouse_rsi/config/embodied_evo.example.json").read_text())
    cfg["recording"] = {"primary": "both", "dataset_root": str(tmp_path / "datasets")}
    cfg["services"]["model"] = {"adapter": "test_model"}
    cfg["code_session"].update(
        knowledge_root=str(tmp_path / "knowledge"), frozen_root=str(tmp_path / "frozen")
    )
    responses = iter(
        [
            call(
                "python.execute",
                {
                    "code": "marker=19\nstep({'value':[0.1,0,0,0,0,0,0]})\n"
                    "step({'value':[0.2,0,0,0,0,0,0]})\nraise ValueError('after actions')"
                },
            ),
            call(
                "python.execute", {"code": "assert marker==19\nstep({'value':[0.3,0,0,0,0,0,0]})"}
            ),
            finish(),
        ]
    )

    class Model(BaseAdapter):
        operations = frozenset({"generate"})

        def call(self, operation, payload, options, context):
            from robouse_rsi.core.recording import record_evidence

            record_evidence("llm", "request.submitted", **payload)
            result = next(responses)
            record_evidence("llm", "response.received", body={"raw_text": json.dumps(result)})
            return result

    registry = builtin_registry()
    registry.register("test_model", lambda spec: Model())
    definitions, bindings = validate_config(cfg)
    output = tmp_path / "run"
    with ServiceRuntime(definitions, bindings, registry) as services:
        result = execute_agent(cfg, services, output)
    assert result["benchmark"]["steps"] == 3
    check_products(output, method="embodied_evo", frames=3, cameras=2, llm_samples=3)

    from lerobot.datasets.lerobot_dataset import LeRobotDataset

    from robouse_rsi.evaluation.records.dataset_paths import dataset_directory

    manifest = json.loads((output / "manifest.json").read_text())
    segments = manifest["datasets"]["episode_000"]["robot"]
    assert len(segments) == 1
    dataset = LeRobotDataset(
        "robouse_rsi/acceptance",
        root=dataset_directory(output) / segments[0]["path"],
        video_backend="pyav",
    )
    for index, expected in enumerate([0.1, 0.2, 0.3]):
        row = dataset[index]
        assert row["robouse_rsi.control_step"].item() == index
        np.testing.assert_allclose(row["action"][0], expected)
        np.testing.assert_allclose(
            row["next.observation.state"] - row["observation.state"],
            np.eye(1, len(row["observation.state"]))[0] * expected,
        )
