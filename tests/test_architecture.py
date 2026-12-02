"""Dependency boundaries and executable contracts for the reorganized package."""

import ast
import importlib
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

from robouse_rsi.execution.tools import ModelAPI

PACKAGE = Path(__file__).resolve().parents[1] / "robouse_rsi"


def resolved_imports(node, relative):
    if isinstance(node, ast.ImportFrom):
        package = ".".join(("robouse_rsi", *relative.parent.parts))
        name = (
            importlib.util.resolve_name("." * node.level + (node.module or ""), package)
            if node.level
            else (node.module or "")
        )
        return [name, *(name + "." + a.name for a in node.names if a.name != "*")]
    if isinstance(node, ast.Import):
        return [alias.name for alias in node.names]
    return []


def test_dependency_direction_and_cli_ownership():
    subsystems = {
        "orchestration",
        "context",
        "learning",
        "execution",
        "evaluation",
        "robotics",
        "runtime",
        "integrations",
        "methods",
        "core",
        "config",
        "cli",
        "ui",
        "utils",
    }
    forbidden = {layer: {"cli", "ui"} for layer in subsystems - {"cli", "ui"}}
    forbidden.update(
        {
            "core": subsystems - {"core"},
            "utils": subsystems - {"utils"},
            "robotics": {
                "orchestration",
                "execution",
                "evaluation",
                "methods",
                "runtime",
                "integrations",
                "cli",
                "ui",
            },
            "context": {
                "learning",
                "orchestration",
                "execution",
                "methods",
                "runtime",
                "integrations",
                "cli",
                "ui",
            },
            "learning": {
                "orchestration",
                "execution",
                "methods",
                "runtime",
                "integrations",
                "cli",
                "ui",
            },
            "integrations": {"execution", "orchestration", "methods", "runtime", "cli", "ui"},
            "config": {"methods", "runtime", "cli", "ui"},
            "ui": {
                "orchestration",
                "context",
                "execution",
                "methods",
                "runtime",
                "integrations",
                "cli",
            },
        }
    )
    # Component implementations must be reusable without importing a reference recipe.
    for layer in subsystems - {"methods", "cli"}:
        forbidden[layer].add("methods")
    # No empty placeholder subsystem or old horizontal package may pass the scan.
    for layer in subsystems:
        assert list((PACKAGE / layer).rglob("*.py")), layer
    for retired in ("components", "analysis", "assets", "memory"):
        assert not list((PACKAGE / retired).rglob("*.py")), retired
    violations = []
    for path in PACKAGE.rglob("*.py"):
        relative = path.relative_to(PACKAGE)
        layer = relative.parts[0]
        tree = ast.parse(path.read_text())
        for node in ast.walk(tree):
            imports = resolved_imports(node, relative)
            for name in imports:
                if layer != "cli" and name.startswith("assets.preparation"):
                    violations.append(f"{relative}:{node.lineno} -> {name}")
                if name.startswith("robouse_rsi.") and name.split(".")[1] in forbidden.get(
                    layer, set()
                ):
                    violations.append(f"{relative}:{node.lineno} -> {name}")
                if layer == "ui" and name.startswith("robouse_rsi.evaluation."):
                    assert name.startswith(
                        (
                            "robouse_rsi.evaluation.records",
                            "robouse_rsi.evaluation.metrics",
                            "robouse_rsi.evaluation.comparison.paired",
                            "robouse_rsi.evaluation.comparison.supervision",
                        )
                    ), (relative, name)
                if name == "argparse" and layer != "cli":
                    violations.append(f"{relative}:{node.lineno} owns command parsing")
            if isinstance(node, (ast.List, ast.Tuple)):
                for left, right in zip(node.elts, node.elts[1:]):
                    if (
                        isinstance(left, ast.Constant)
                        and left.value == "-m"
                        and isinstance(right, ast.Constant)
                        and isinstance(right.value, str)
                        and right.value.startswith("robouse_rsi.")
                        and not right.value.startswith("robouse_rsi.cli.")
                    ):
                        violations.append(f"{relative}:{node.lineno} launches {right.value}")
    assert violations == []


def test_tools_share_validation_and_exclude_privileged_operations():
    service = Mock()
    api = ModelAPI(service=service)
    api.invoke("move_to", xyz=[1, 2, 3], gripper="open")
    service.call.assert_called_once_with(
        {"xyz": [1.0, 2.0, 3.0], "gripper": -1.0}, operation="move_to"
    )
    service.reset_mock()
    for operation, parameters in [
        ("harness_oracle_grasp", {}),
        ("move_to", {"xyz": [float("nan"), 0, 0]}),
        ("call_cosmos", {"num_chunks": 0}),
    ]:
        with pytest.raises(ValueError):
            api.invoke(operation, **parameters)
    service.call.assert_not_called()


def test_native_observation_protocols_keep_mobile_base_distinction():
    from robouse_rsi.integrations.benchmarks.observations.robocasa import (
        prepare_arm_observation,
        prepare_observation,
    )

    raw = {
        key: np.zeros((2, 2, 3), dtype=np.uint8)
        for key in (
            "robot0_agentview_left_image",
            "robot0_agentview_right_image",
            "robot0_eye_in_hand_image",
        )
    }
    raw.update(
        robot0_gripper_qpos=np.zeros(2),
        robot0_eef_pos=np.zeros(3),
        robot0_eef_quat=np.ones(4),
        robot0_base_pos=np.ones(3),
        robot0_base_quat=np.ones(4),
        robot0_base_to_eef_pos=np.ones(3),
        robot0_base_to_eef_quat=np.ones(4),
    )
    arm, mobile = prepare_arm_observation(raw), prepare_observation(raw)
    assert set(mobile) - set(arm) == {"proprio_ext", "proprio_base_rel"}
    np.testing.assert_array_equal(arm["proprio"], mobile["proprio"])
    assert mobile["proprio_ext"].shape == (7,)


def test_composed_native_controls_preserve_masking_and_motion_limits():
    from robouse_rsi.config.control.robocasa import MAX_STEP_M
    from robouse_rsi.runtime.hosts.robocasa import RecoveryEnvService

    host = object.__new__(RecoveryEnvService)
    host._proprio_state = lambda: {"eef": [0, 0, 0]}
    assert host.read_state() == {"state": {"eef": [0, 0, 0]}}
    host._require_env = Mock()
    host._spend_action = Mock()
    driver = SimpleNamespace(lift=Mock(return_value={"ok": True}))
    host._primitive_driver = lambda: driver
    host._finish_action = lambda result: result
    host._step_count = 7
    assert host.lift(1.0)["step_count"] == 7
    assert driver.lift.call_args.args[0] == MAX_STEP_M
    host._spend_action.assert_called_once_with("lift")


def test_quota_helper_is_import_safe_and_ignores_successful_answer_text():
    from robouse_rsi.integrations.providers.quota import quota_blocked

    assert not quota_blocked({"result": "HTTP 429 quota", "subtype": "success"})
    assert quota_blocked({"is_error": True, "error": "insufficient_quota"})
    assert not quota_blocked({"is_error": True, "error": "file missing"})


def test_openpi_wrapper_does_not_require_openpi_until_model_load():
    module = importlib.import_module("robouse_rsi.integrations.models.pi05_openpi")
    assert module._extract_step_number("weights/40000") == 40000


def test_library_modules_do_not_own_executable_entrypoints():
    for path in PACKAGE.rglob("*.py"):
        if "cli" in path.relative_to(PACKAGE).parts or path.name == "__main__.py":
            continue
        for node in ast.parse(path.read_text()).body:
            assert not (isinstance(node, ast.If) and "__name__" in ast.unparse(node.test)), path


def test_invalid_model_root_raises_without_changing_process_directory(tmp_path):
    from robouse_rsi.integrations.models.robotwin_pi05 import load

    previous = Path.cwd()
    with pytest.raises(FileNotFoundError):
        load({"root": str(tmp_path)})
    assert Path.cwd() == previous


def test_cli_shells_are_only_compatibility_adapters():
    for path in (PACKAGE / "cli/scripts").glob("*.sh"):
        source = path.read_text()
        assert len(source.splitlines()) <= 12, path
        assert "<<" not in source, path
        assert "kill " not in source and "pkill" not in source, path


def test_builtin_workflows_do_not_import_service_clients_or_benchmark_adapters():
    for path in (PACKAGE / "orchestration/workflows").glob("*.py"):
        for node in ast.walk(ast.parse(path.read_text())):
            for name in resolved_imports(node, path.relative_to(PACKAGE)):
                assert not name.startswith(
                    ("robouse_rsi.runtime.services", "robouse_rsi.integrations")
                ), (
                    path.name,
                    name,
                )
