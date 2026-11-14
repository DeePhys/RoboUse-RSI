"""Migration contracts: installed module names, isolation, and resource paths."""

import importlib.util
import json
from pathlib import Path

import pytest

from openrsi.config.policies import POLICIES

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize(
    ("command", "module_name"),
    [
        ("status", "openrsi.evaluation.records.status"),
        ("summarize", "openrsi.evaluation.metrics.summarize"),
        ("visualize", "openrsi.evaluation.visualization"),
        ("supervision", "openrsi.evaluation.records.supervision"),
    ],
)
def test_public_analysis_commands_reach_relocated_handlers(
    command, module_name, monkeypatch, tmp_path
):
    from openrsi.cli.main import main

    module = importlib.import_module(module_name)
    calls = []
    monkeypatch.setattr(module, "run", lambda batch: calls.append(batch))
    assert main(["analysis", command, str(tmp_path)]) == 0
    assert calls == [tmp_path]


@pytest.mark.parametrize(
    "manifest", ["subsystem-migration", "method-components-migration", "method-extension-migration"]
)
def test_every_relocated_python_module_has_a_discoverable_destination(manifest):
    moves = json.loads((ROOT / f"tests/fixtures/migrations/{manifest}.json").read_text())["moves"]
    for old, new in moves.items():
        assert (ROOT / new).is_file(), (old, new)
        # The latest split deliberately restores method-owned source paths.
        restored = json.loads(
            (ROOT / "tests/fixtures/migrations/method-extension-migration.json").read_text()
        )["moves"].values()
        if (
            old != new
            and old not in restored
            and old != "openrsi/execution/policies/icl/__init__.py"
        ):
            assert not (ROOT / old).is_file(), old
        if new.endswith(".py"):
            module = new.removesuffix("/__init__.py").removesuffix(".py").replace("/", ".")
            spec = importlib.util.find_spec(module)
            assert spec is not None and spec.origin == str(ROOT / new), module


def test_deployment_catalog_resolves_both_models_and_method_policies():
    for definition in POLICIES.values():
        module, _ = definition.factory.split(":")
        assert importlib.util.find_spec(module) is not None, definition.factory
    assert POLICIES["icl"].kind == "workflow"
    assert POLICIES["icl"].factory.startswith("openrsi.methods.robo_icl.policy:")


def test_kernel_rejects_non_api_modules_after_proxy_relocation(tmp_path):
    import pytest

    from openrsi.execution.code.kernel.host import Kernel

    for proxy in (
        "os",
        "openrsi.execution.code.kernel.worker",
        "openrsi.orchestration.assembly.plan_control",
    ):
        with pytest.raises(ValueError, match="robot proxy"):
            Kernel(tmp_path, lambda *args: None, proxy=proxy)


def test_record_readers_and_metrics_cannot_import_execution_or_evaluation_runners():
    import ast

    from test_architecture import resolved_imports

    package = ROOT / "openrsi"
    paths = [
        *(package / "evaluation/records").rglob("*.py"),
        *(package / "evaluation/metrics").rglob("*.py"),
        package / "evaluation/comparison/paired.py",
        package / "evaluation/comparison/supervision.py",
        package / "evaluation/visualization.py",
    ]
    forbidden = (
        "openrsi.execution",
        "openrsi.orchestration",
        "openrsi.methods",
        "openrsi.runtime",
        "openrsi.integrations",
        "openrsi.cli",
        "openrsi.ui",
        "openrsi.evaluation.runners",
        "openrsi.evaluation.comparison.acceleration",
    )
    for path in paths:
        for node in ast.walk(ast.parse(path.read_text())):
            for name in resolved_imports(node, path.relative_to(package)):
                assert not name.startswith(forbidden), (path, name)


def test_external_adapters_cannot_import_running_code_sessions():
    import ast

    from test_architecture import resolved_imports

    package = ROOT / "openrsi"
    for path in (package / "integrations").rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text())):
            for name in resolved_imports(node, path.relative_to(package)):
                assert not name.startswith(
                    (
                        "openrsi.execution.code.kernel",
                        "openrsi.execution.code.session",
                        "openrsi.execution.actions.capabilities",
                        "openrsi.execution.policies.rollout",
                    )
                ), (path, name)
