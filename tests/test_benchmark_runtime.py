"""Environment selection and version failures must happen without source patches."""

from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from robouse_rsi.config import benchmark_runtime as runtime


def test_select_runtime_precedence_and_no_controller_fallback(tmp_path, monkeypatch):
    monkeypatch.setattr(runtime, "PROJECT_ROOT", tmp_path)
    monkeypatch.delenv("ROBODOJO_PYTHON", raising=False)
    monkeypatch.delenv("ROBOUSE_RSI_SIM_PYTHON", raising=False)
    standard = tmp_path / ".venvs/robodojo/bin/python"
    legacy = tmp_path / ".venvs/robodojo-cloth/bin/python"
    assert runtime.simulator_python() == str(standard)
    legacy.parent.mkdir(parents=True)
    legacy.touch()
    assert runtime.simulator_python() == str(legacy)
    standard.parent.mkdir(parents=True)
    standard.touch()
    assert runtime.simulator_python() == str(standard)
    monkeypatch.setenv("ROBOUSE_RSI_SIM_PYTHON", "/sim")
    assert runtime.simulator_python() == "/sim"
    monkeypatch.setenv("ROBODOJO_PYTHON", "/benchmark")
    assert runtime.simulator_python() == "/benchmark"
    assert runtime.simulator_python(explicit="/explicit") == "/explicit"


def test_supported_runtime(monkeypatch):
    monkeypatch.setattr(runtime, "sys", SimpleNamespace(version_info=(3, 11)))
    monkeypatch.setattr(runtime, "version", lambda name: "5.1.0.0")
    runtime.validate_runtime()


@pytest.mark.parametrize("installed", ["6.0.1.0", "5.10.0", None])
def test_unsupported_simulator_has_actionable_error(monkeypatch, installed):
    monkeypatch.setattr(runtime, "sys", SimpleNamespace(version_info=(3, 11)))
    if installed is None:
        monkeypatch.setattr(runtime, "version", Mock(side_effect=runtime.PackageNotFoundError))
    else:
        monkeypatch.setattr(runtime, "version", lambda name: installed)
    with pytest.raises(RuntimeError, match="install-robodojo.sh"):
        runtime.validate_runtime()


def test_unsupported_python_rejected_before_simulator_import(monkeypatch):
    monkeypatch.setattr(runtime, "version", lambda name: "5.1.0.0")

    # Main test environment is 3.12; use an explicit tuple subclass for isolation.
    class Version(tuple):
        major = 3
        minor = 12

    monkeypatch.setattr(runtime, "sys", SimpleNamespace(version_info=Version((3, 12))))
    with pytest.raises(RuntimeError, match="Python 3.12; need 3.11"):
        runtime.validate_runtime()
