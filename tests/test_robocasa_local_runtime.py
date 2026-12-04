import os
import subprocess
from pathlib import Path
from unittest.mock import Mock

import pytest

from robouse_rsi.evaluation.recovery import failure, replay

ROOT = Path(__file__).resolve().parents[1]
CONTROLLER = Path("cosmos_policy/experiments/robot/robocasa/robocasa_controller_configs.pkl")


@pytest.mark.parametrize("layout", ["source", "nested", "installed", "checkout"])
def test_recovery_entrypoints_resolve_controller_source(layout, tmp_path, monkeypatch):
    with monkeypatch.context() as patch:
        patch.delenv("COSMOS_POLICY_SRC", raising=False)
        patch.delenv("COSMOS_POLICY_ROOT", raising=False)
        if layout == "source":
            source = tmp_path / "direct-checkout"
            patch.setenv("COSMOS_POLICY_SRC", str(source))
            patch.setenv("COSMOS_POLICY_ROOT", str(tmp_path / "unused-root"))
        elif layout == "nested":
            patch.setenv("COSMOS_POLICY_ROOT", str(tmp_path))
            source = tmp_path / "src/cosmos-policy"
        else:
            source = tmp_path / "checkout"
            package = source / "cosmos_policy"
            (source / CONTROLLER).parent.mkdir(parents=True)
            (source / CONTROLLER).touch()
            if layout == "installed":
                (package / "__init__.py").touch()
                patch.syspath_prepend(str(source))
            else:
                patch.chdir(source)
                patch.setattr(
                    "robouse_rsi.integrations.benchmarks.robocasa_factory.find_spec", lambda _: None
                )
        expected = source / CONTROLLER
        assert failure.recovery_controller_path() == expected
        create_env = Mock(return_value=object())
        patch.setattr(replay, "create_robocasa_env", create_env)
        env, cfg = replay.build_env_and_cfg(
            {"task": "CloseDrawer", "env_seed": 500, "episode_index": 12},
            run_id="local-source",
            output_dir=tmp_path,
        )
        assert cfg.controller_configs_path == expected
        assert env is create_env.return_value
        create_env.assert_called_once_with(cfg, seed=500, episode_idx=12)


@pytest.mark.parametrize("base,lane", [("0", "0"), ("65536", "0"), ("65535", "1"), ("abc", "0")])
def test_invalid_simulator_port_fails_before_startup(base, lane):
    completed = subprocess.run(
        ["bash", str(ROOT / "robouse_rsi/runtime/launch/supervision_lane.sh"), lane],
        env={**os.environ, "SIM_PORT_BASE": base},
        capture_output=True,
        text=True,
        timeout=10,
    )
    assert completed.returncode == 2
    assert "SIM_PORT_BASE" in completed.stderr
