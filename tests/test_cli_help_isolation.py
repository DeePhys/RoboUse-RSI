import subprocess
import sys

import pytest

from robouse_rsi.utils.paths import PROJECT_ROOT


@pytest.mark.parametrize(
    "module,command",
    [
        ("analysis", "paired"),
        ("analysis", "ui"),
        ("analysis", "organize_artifacts"),
        ("analysis", "organize_records"),
        ("methods", "run"),
        ("motion", "evaluate"),
        ("run", "batch"),
        ("run", "benchmark"),
        ("run", "supervise"),
        ("run", "launch"),
        ("serve", "health"),
        ("serve", "quota"),
        ("serve", "file_relay"),
        ("tools", "harness"),
        ("tools", "model"),
        ("hexashell", "run"),
        ("pyrualean", "run"),
        ("pyrualean", "worker"),
        ("robot_cells", "worker"),
        ("supervision", "qwen"),
        ("supervision", "responses"),
        ("supervision", "codex"),
        ("supervision", "screen"),
        ("assets", "models"),
    ],
)
@pytest.mark.parametrize("argument,exit_code", [("--help", 0), ("--invalid-option", 2)])
def test_cli_handles_help_and_invalid_arguments_without_execution_dependencies(
    module, command, argument, exit_code
):
    script = """
import builtins
import importlib
import sys

blocked = (
    "assets.preparation",
    "robouse_rsi.runtime.launch",
    "robouse_rsi.runtime.services",
    "robouse_rsi.runtime.recording",
    "robouse_rsi.execution",
    "robouse_rsi.evaluation.comparison",
    "robouse_rsi.evaluation.runners",
    "robouse_rsi.integrations.providers",
    "robouse_rsi.ui.server",
    "robouse_rsi.utils.image",
)
original_import = builtins.__import__

def guarded_import(name, *args, **kwargs):
    if any(name == prefix or name.startswith(prefix + ".") for prefix in blocked):
        raise AssertionError(f"Execution dependency imported before argument handling: {name}")
    return original_import(name, *args, **kwargs)

builtins.__import__ = guarded_import
module = importlib.import_module("robouse_rsi.cli.commands." + sys.argv[1])
getattr(module, sys.argv[2])([sys.argv[3]])
raise AssertionError("Argument handling should exit before command execution")
"""
    result = subprocess.run(
        [sys.executable, "-c", script, module, command, argument],
        cwd=PROJECT_ROOT,
        capture_output=True,
        text=True,
        timeout=15,
    )
    assert result.returncode == exit_code, result.stderr
    assert "usage:" in result.stdout + result.stderr
