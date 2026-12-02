"""Behavioral checks for owned factories, lifecycle, batching and service cleanup."""

import sys
import threading
from types import ModuleType, SimpleNamespace
from unittest.mock import Mock, patch

import numpy as np
import pytest

from robouse_rsi.core.types import Action, ActionChunk
from robouse_rsi.execution.policies.rollout import eval_one_episode_batch
from robouse_rsi.integrations.benchmarks.loading import create_environment, load_benchmark
from robouse_rsi.integrations.models.loading import load_model
from robouse_rsi.integrations.models.policy import BasePolicy
from robouse_rsi.integrations.transport.policy import HttpRpcServer, PolicyClient, dispatch_for
from robouse_rsi.runtime.services import RoleBinding, ServiceRuntime, ServiceSpec, builtin_registry


def test_robocasa_factory_preserves_native_arguments(monkeypatch):
    suite = ModuleType("robosuite")
    suite.make = Mock(return_value=object())
    monkeypatch.setitem(sys.modules, "robocasa", ModuleType("robocasa"))
    monkeypatch.setitem(sys.modules, "robosuite", suite)
    settings = {
        "env_name": "PnPCounterToCab",
        "robots": "PandaMobile",
        "seed": 7,
        "controller_configs": {"type": "OSC_POSE"},
        "layout_and_style_ids": ((1, 2),),
    }
    assert create_environment("robocasa", settings=settings) is suite.make.return_value
    suite.make.assert_called_once_with(**settings)


def test_robodojo_factory_routes_to_owned_adapter():
    with (
        patch("robouse_rsi.integrations.benchmarks.loading.configure_imports"),
        patch("robouse_rsi.integrations.benchmarks.robodojo.factory.create_environment") as create,
    ):
        config, app = object(), object()
        assert create_environment("robodojo", config=config, app=app) is create.return_value
        create.assert_called_once_with(config=config, app=app)


def test_robotwin_factory_calls_native_task():
    native = SimpleNamespace(task=Mock(return_value=object()))
    with (
        patch("robouse_rsi.integrations.benchmarks.loading.configure_imports"),
        patch("importlib.import_module", return_value=native),
    ):
        assert create_environment("robotwin", task_name="task") is native.task.return_value
        native.task.assert_called_once_with()


def test_robocasa_session_terminal_chunk_and_thread_affinity():
    class Env:
        action_dim = 2
        horizon = 4
        steps = 0
        closed = False

        def reset(self):
            self.steps = 0
            return {"instruction": "move"}

        def step(self, action):
            self.steps += 1
            return {"instruction": "move", "robot0_state": np.array(action)}, 0, False, {}

        def _check_success(self):
            return self.steps == 2

        def close(self):
            self.closed = True

    env = Env()
    with patch("robouse_rsi.integrations.benchmarks.loading.create_environment", return_value=env):
        with load_benchmark("robocasa") as session:
            assert session.reset().step == 0
            receipt = session.execute(
                ActionChunk(tuple(Action("robot", "control", {"value": [1, 2]}) for _ in range(4)))
            )
            assert receipt.requested == 4 and receipt.executed == 2
            assert session.result().success and session.observe().step == 2
            errors = []

            def wrong_thread():
                try:
                    session.observe()
                except RuntimeError as error:
                    errors.append(str(error))

            thread = threading.Thread(target=wrong_thread)
            thread.start()
            thread.join()
            assert "creating thread" in errors[0]
    assert env.closed


def test_models_are_lazy_and_validate_benchmark_before_import():
    with patch("robouse_rsi.integrations.models.loading.importlib.import_module") as importer:
        with pytest.raises(ValueError, match="supports"):
            load_model("pi05", {}, benchmark="robodojo")
    importer.assert_not_called()


def test_same_lifecycle_over_real_rpc_and_service_binding(monkeypatch):
    class Model(BasePolicy):
        def get_action(self):
            if self._observation is None:
                raise RuntimeError("missing observation")
            return np.asarray(self._observation["state"])[None, :] * 2

    model = Model()
    model.reset()
    server = HttpRpcServer(("127.0.0.1", 0), dispatch_for(model))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    url = f"http://127.0.0.1:{server.server_port}"
    try:
        with ServiceRuntime(
            {"p": ServiceSpec("policy_rpc", {"endpoint": url})},
            {"vla": RoleBinding("p", ("predict_actions", "reset"))},
            builtin_registry(),
        ) as services:
            client = services.role("vla")
            client.call(operation="reset")
            result = client.call({"state": np.array([1.0, 2.0])}, operation="predict_actions")
            np.testing.assert_array_equal(result, [[2.0, 4.0]])
            client.call(operation="reset")
            with pytest.raises(RuntimeError):
                PolicyClient(url).get_action()
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


def test_batch_never_executes_a_finished_environment():
    class Env:
        steps = {3: 0, 9: 0}
        limits = {3: 1, 9: 3}
        trace = []

        def get_running_env_idx_list(self):
            return [idx for idx in self.steps if self.steps[idx] < self.limits[idx]]

        def is_episode_end(self):
            return not self.get_running_env_idx_list()

        def get_obs_batch(self, ids):
            return [{"env_idx": idx} for idx in ids]

        def take_action_batch(self, actions, ids):
            assert set(ids) <= set(self.get_running_env_idx_list())
            self.trace.append(list(ids))
            for idx in ids:
                self.steps[idx] += 1

    class Client:
        def call(self, func_name, obs=None):
            if func_name == "get_action_batch":
                return [[{"value": idx}] * 3 for idx in obs]

    env = Env()
    eval_one_episode_batch(env, Client())
    assert env.trace == [[3, 9], [9], [9]]


def test_local_policy_failed_start_cleans_process_and_private_config(tmp_path):
    from robouse_rsi.integrations.models.service import LocalPolicyAdapter

    adapter = LocalPolicyAdapter(
        ServiceSpec(
            "local_policy",
            {
                "model": "icl",
                "port": 18700,
                "python": sys.executable,
                "log": str(tmp_path / "server.log"),
            },
        )
    )
    process = Mock()
    process.poll.return_value = None
    with (
        patch("socket.socket"),
        patch("subprocess.Popen", return_value=process),
        patch.object(adapter, "ready", side_effect=ValueError("bad health")),
    ):
        with pytest.raises(ValueError):
            adapter.start()
    process.terminate.assert_called_once()
    assert adapter.log.closed and not adapter._config_path.exists()


def test_benchmark_launcher_finds_tools_from_selected_venv(monkeypatch, tmp_path):
    from robouse_rsi.cli.commands.run import benchmark as run

    python = tmp_path / "venv/bin/python"
    monkeypatch.setenv("ROBODOJO_PYTHON", str(python))
    monkeypatch.setenv("PATH", "/usr/bin")
    with patch("robouse_rsi.runtime.launch.benchmark.subprocess.run") as launch:
        launch.return_value.returncode = 7
        assert run(["robodojo", "--task", "align_blocks"]) == 7
    assert launch.call_args.kwargs["env"]["PATH"].split(":")[0] == str(python.parent)


def test_robodojo_fast_shutdown_preserves_startup_failure(monkeypatch, tmp_path):
    import importlib.util
    from pathlib import Path

    app = Mock()
    app.close.side_effect = lambda **kwargs: sys.exit(kwargs.get("exit_code", 0))
    launcher = Mock(return_value=SimpleNamespace(app=app))
    fake_app_module = ModuleType("isaaclab.app")
    fake_app_module.AppLauncher = launcher
    monkeypatch.setitem(sys.modules, "isaaclab.app", fake_app_module)
    render_sync = ModuleType("env.camera_manager.capture.render_sync")
    render_sync.add_zero_delay_kit_args = Mock(
        side_effect=lambda args: setattr(args, "kit_args", "--synchronized-capture")
    )
    monkeypatch.setitem(sys.modules, "env.camera_manager.capture.render_sync", render_sync)
    path = Path(__file__).parents[1] / "robouse_rsi/runtime/hosts/robodojo.py"
    spec = importlib.util.spec_from_file_location("benchmark_startup_test", path)
    module = importlib.util.module_from_spec(spec)
    with patch("robouse_rsi.runtime.hosts.robodojo_imports.configure_imports"):
        spec.loader.exec_module(module)

    data = tmp_path / "data"
    layout = data / "Assets/Eval_Layout/RoboDojo/arx_x5/0/align_blocks_0.json"
    layout.parent.mkdir(parents=True)
    layout.write_text("{}")
    args = SimpleNamespace(
        task="align_blocks", seed=0, layout=0, data_root=data, results_root=tmp_path / "results"
    )
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("ROBOUSE_RSI_DATA_ROOT", "")
    monkeypatch.setenv("ROBOUSE_RSI_RESULTS_ROOT", "")

    def importing(name):
        if name == "env.global_configs":
            return SimpleNamespace(BENCHMARK="RoboDojo")
        raise RuntimeError("simulator import failed")

    with (
        patch("robouse_rsi.config.benchmark_runtime.validate_runtime"),
        patch.object(module.importlib, "import_module", side_effect=importing),
    ):
        with pytest.raises(SystemExit) as stopped:
            module.run_from_options(args)
    assert stopped.value.code == 1
    render_sync.add_zero_delay_kit_args.assert_called_once_with(args)
    assert launcher.call_args.args[0].kit_args == "--synchronized-capture"
    app.close.assert_called_once_with(exit_code=1)


def test_benchmark_uses_installed_compatible_python_and_smoke_route(monkeypatch, tmp_path):
    from robouse_rsi.runtime.launch import benchmark as launcher

    monkeypatch.setattr(launcher, "ROOT", tmp_path)
    monkeypatch.delenv("ROBOTWIN_PYTHON", raising=False)
    monkeypatch.delenv("ROBOUSE_RSI_PYTHON", raising=False)
    python = tmp_path / ".venvs/robotwin/bin/python"
    python.parent.mkdir(parents=True)
    python.touch()
    with patch.object(launcher.subprocess, "run") as process:
        process.return_value.returncode = 0
        launcher.run_benchmark(["robotwin", "--smoke-test", "--output", "result"])
    command = process.call_args.args[0]
    assert command[:4] == [str(python), "-m", "robouse_rsi.cli.main", "smoke"]
    assert "--smoke-test" not in command
    assert command[-2:] == ["--benchmark", "robotwin"]

    monkeypatch.setenv("ROBOTWIN_PYTHON", "/explicit/python")
    with patch.object(launcher.subprocess, "run") as process:
        process.return_value.returncode = 0
        launcher.run_benchmark(["robotwin", "--config", "episode.json"])
    assert process.call_args.args[0][0] == "/explicit/python"


def test_native_codecs_report_running_and_actual_action_count():
    from robouse_rsi.integrations.benchmarks.codecs.robocasa import RoboCasaCodec
    from robouse_rsi.integrations.benchmarks.codecs.robotwin import RoboTwinCodec

    casa = RoboCasaCodec()
    env = SimpleNamespace(_check_success=lambda: False, horizon=1000)
    assert casa.result(env).status == "running"
    casa.done = True
    assert casa.result(env).status == "finished"

    twin = RoboTwinCodec(action_type="qpos")
    env = SimpleNamespace(check_success=lambda: False, take_action_cnt=0, step_lim=1000)

    def take_action(payload, action_type):
        env.take_action_cnt += 1

    env.take_action = take_action
    assert twin.result(env).status == "running"
    twin.execute(env, ActionChunk((Action("robot", "control", {"value": [0] * 14}),)))
    assert twin.observation({}).step == 1
    env.take_action_cnt = 1000
    assert twin.result(env).status == "step_limit"


def test_policy_evaluation_returns_native_verdict_with_decision_budget(monkeypatch):
    from contextlib import nullcontext

    from robouse_rsi.core.types import EpisodeResult
    from robouse_rsi.evaluation.runners import policy

    session = Mock()
    session.is_done.return_value = False
    session.reset.return_value.instruction = "pick up"
    session.observe.return_value.instruction = "pick up"
    session.native_observation.return_value = {}
    session.result.return_value = EpisodeResult(False, 2, "running")
    client = Mock()
    client.predict_actions.return_value = [[1, 2]]
    monkeypatch.setattr(policy, "PolicyClient", lambda endpoint: client)
    monkeypatch.setattr(policy, "definition", lambda name: SimpleNamespace(benchmarks={"robocasa"}))
    monkeypatch.setattr(policy, "load_benchmark", lambda *args, **kwargs: nullcontext(session))
    monkeypatch.setattr(
        "robouse_rsi.integrations.benchmarks.observations.robocasa.prepare_observation",
        lambda observation, flip: observation,
    )

    result = policy.run(
        {
            "benchmark": "robocasa",
            "model": "test",
            "endpoint": "local",
            "seed": 7,
            "max_decisions": 2,
        }
    )
    assert result == {
        "decisions": 2,
        "status": "decision_budget_exhausted",
        "success": False,
        "steps": 2,
        "metrics": {},
    }
    assert [call.args[0]["seed"] for call in client.predict_actions.call_args_list] == [7, 8]
    assert session.execute.call_count == session.observe.call_count == 2
    client.close.assert_called_once_with()
