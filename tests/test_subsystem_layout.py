"""Migration contracts: installed module names, isolation, and resource paths."""

import importlib.util
import json
from pathlib import Path

import pytest
from external_assets import asset_file

from robouse_rsi.config.policies import POLICIES

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize(
    ("command", "module_name"),
    [
        ("status", "robouse_rsi.evaluation.records.status"),
        ("summarize", "robouse_rsi.evaluation.metrics.summarize"),
        ("visualize", "robouse_rsi.evaluation.visualization"),
        ("supervision", "robouse_rsi.evaluation.records.supervision"),
    ],
)
def test_public_analysis_commands_reach_relocated_handlers(
    command, module_name, monkeypatch, tmp_path
):
    from robouse_rsi.cli.main import main

    module = importlib.import_module(module_name)
    calls = []
    monkeypatch.setattr(module, "run", lambda batch: calls.append(batch))
    assert main(["analysis", command, str(tmp_path)]) == 0
    assert calls == [tmp_path]


# The external manifests record earlier migrations. Follow the second move when
# checking those historical paths against the installed package.
RECOVERY = "robouse_rsi/orchestration/recovery/execution/"
SUBSYSTEM_MOVES = {
    "robouse_rsi/robotics/representations/eef_docs.py": "robouse_rsi/robotics/guidance/x5_cartesian.py",
    "robouse_rsi/robotics/representations/x5_notes.py": "robouse_rsi/robotics/guidance/x5_joints.py",
    "robouse_rsi/integrations/benchmarks/motion/trace.py": "robouse_rsi/integrations/benchmarks/robodojo/motion/trace.py",
    "robouse_rsi/context/memory/storage/corpus.py": "robouse_rsi/context/knowledge/corpus.py",
    "robouse_rsi/context/retrieval/units.py": "robouse_rsi/context/protocols/encoding.py",
    "robouse_rsi/context/selection/fewshot_select.py": "robouse_rsi/methods/spotter/examples.py",
    "robouse_rsi/context/selection/supervision_examples.py": "robouse_rsi/methods/spotter/examples.py",
    "robouse_rsi/learning/distillation/grounded_plan.py": "robouse_rsi/learning/plans/grounded_plan.py",
    **{
        RECOVERY + name: "robouse_rsi/execution/recovery/" + name
        for name in (
            "__init__.py",
            "robocasa.py",
            "robodojo.py",
            "robodojo_supervision.py",
            "robotwin.py",
        )
    },
    **{
        RECOVERY + name: "robouse_rsi/evaluation/recovery/" + name
        for name in ("anchors.py", "diagnostic.py", "failure.py", "replay.py")
    },
    RECOVERY + "attempts.py": "robouse_rsi/evaluation/records/attempts.py",
    "robouse_rsi/orchestration/supervision/runner.py": "robouse_rsi/runtime/runners/window_supervision.py",
    "robouse_rsi/orchestration/supervision/supervisor.py": "robouse_rsi/runtime/launch/supervision.py",
}


@pytest.mark.parametrize(
    "manifest", ["subsystem-migration", "method-components-migration", "method-extension-migration"]
)
def test_every_relocated_python_module_has_a_discoverable_destination(manifest):
    moves = json.loads((asset_file(f"tests/fixtures/migrations/{manifest}.json")).read_text())[
        "moves"
    ]
    # Some historical moves also list documentation, which is maintained separately.
    restored = json.loads(
        asset_file("tests/fixtures/migrations/method-extension-migration.json").read_text()
    )["moves"].values()
    for old, new in moves.items():
        if not new.endswith(".py"):
            continue
        new = SUBSYSTEM_MOVES.get(new, new)
        assert (ROOT / new).is_file(), (old, new)
        if (
            old != new
            and old not in restored
            and old != "robouse_rsi/execution/policies/icl/__init__.py"
        ):
            assert not (ROOT / old).is_file(), old
        module = new.removesuffix("/__init__.py").removesuffix(".py").replace("/", ".")
        spec = importlib.util.find_spec(module)
        assert spec is not None and spec.origin == str(ROOT / new), module


def test_deployment_catalog_resolves_both_models_and_method_policies():
    for definition in POLICIES.values():
        module, _ = definition.factory.split(":")
        assert importlib.util.find_spec(module) is not None, definition.factory
    assert POLICIES["icl"].kind == "workflow"
    assert POLICIES["icl"].factory.startswith("robouse_rsi.methods.robo_icl.policy:")


def test_kernel_rejects_non_api_modules_after_proxy_relocation(tmp_path):
    import pytest

    from robouse_rsi.execution.code.kernel.host import Kernel

    for proxy in (
        "os",
        "robouse_rsi.execution.code.kernel.worker",
        "robouse_rsi.orchestration.assembly.plan_control",
    ):
        with pytest.raises(ValueError, match="robot proxy"):
            Kernel(tmp_path, lambda *args: None, proxy=proxy)


def test_record_readers_and_metrics_cannot_import_execution_or_evaluation_runners():
    import ast

    from test_architecture import resolved_imports

    package = ROOT / "robouse_rsi"
    paths = [
        *(package / "evaluation/records").rglob("*.py"),
        *(package / "evaluation/metrics").rglob("*.py"),
        package / "evaluation/comparison/paired.py",
        package / "evaluation/comparison/supervision.py",
        package / "evaluation/visualization.py",
    ]
    forbidden = (
        "robouse_rsi.execution",
        "robouse_rsi.orchestration",
        "robouse_rsi.methods",
        "robouse_rsi.runtime",
        "robouse_rsi.integrations",
        "robouse_rsi.cli",
        "robouse_rsi.ui",
        "robouse_rsi.evaluation.runners",
        "robouse_rsi.evaluation.comparison.acceleration",
    )
    for path in paths:
        for node in ast.walk(ast.parse(path.read_text())):
            for name in resolved_imports(node, path.relative_to(package)):
                assert not name.startswith(forbidden), (path, name)


def test_external_adapters_cannot_import_running_code_sessions():
    import ast

    from test_architecture import resolved_imports

    package = ROOT / "robouse_rsi"
    for path in (package / "integrations").rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text())):
            for name in resolved_imports(node, path.relative_to(package)):
                assert not name.startswith(
                    (
                        "robouse_rsi.execution.code.kernel",
                        "robouse_rsi.execution.code.session",
                        "robouse_rsi.execution.actions.capabilities",
                        "robouse_rsi.execution.policies.rollout",
                    )
                ), (path, name)
