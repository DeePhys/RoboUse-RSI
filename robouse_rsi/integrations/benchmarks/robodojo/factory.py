"""Construct official RoboDojo environments with explicit RoboUse-RSI adapters.

RoboDojo creates its evaluator class inside a factory and offers no constructor
injection for the policy client. Substitute that one module binding only during
construction, then restore it. Scene, rewards and scoring stay upstream; owned
control/observation methods are bound to this instance, never the native class.
Use a dedicated simulator process: asset globals are configured before imports.
"""

import importlib
import os
from contextlib import contextmanager
from copy import deepcopy
from pathlib import Path
from threading import RLock
from types import MethodType

from robouse_rsi.integrations.benchmarks.control.robodojo_execution import take_action_batch
from robouse_rsi.integrations.benchmarks.observations.robodojo_capture import get_obs_batch
from robouse_rsi.integrations.transport.policy import PolicyClient

_construction_lock = RLock()


def configure_assets(data_root):
    """Call before importing task and observation modules that copy these roots."""
    assets = Path(data_root).expanduser().resolve() / "Assets"
    config = importlib.import_module("env.global_configs")
    config.ASSETS_PATH = str(assets)
    config.OBJECTS_PATH = str(assets / "Object" / config.BENCHMARK)
    config.ROBOTS_PATH = str(assets / "Robots")


@contextmanager
def _constructor(module, client_factory, results_root):
    previous_client = module.WsModelClient
    previous_directory = Path.cwd()
    try:
        module.WsModelClient = client_factory
        os.chdir(results_root)
        yield
    finally:
        module.WsModelClient = previous_client
        os.chdir(previous_directory)


def create_environment(
    *, config, app, client_factory=PolicyClient, data_root=None, results_root=None, **kwargs
):
    """Create a benchmark instance; runtime selects its rollout separately."""
    results_root = Path(results_root or os.environ.get("ROBOUSE_RSI_RESULTS_ROOT") or Path.cwd())
    results_root = results_root.expanduser().resolve()
    results_root.mkdir(parents=True, exist_ok=True)
    with _construction_lock:
        data_root = data_root or os.environ.get("ROBOUSE_RSI_DATA_ROOT")
        if data_root is not None:
            configure_assets(data_root)
        module = importlib.import_module("src.eval_client.eval_env")
        config = deepcopy(config)
        deploy = config.deploy_cfg
        deploy.setdefault(
            "policy_server_url", f"http://{deploy.get('host', 'localhost')}:{deploy['port']}"
        )
        with _constructor(module, client_factory, results_root):
            environment = module.create_eval_env(config=config, app=app, **kwargs)
            # Native construction uses relative paths. Freeze them before the
            # caller's cwd is restored, including the native resume manifest.
            environment.save_dir = str(Path(environment.save_dir).resolve())
            environment._stream_dir = str(Path(environment._stream_dir).resolve())
            environment.obs_config["save_dir"] = environment.save_dir
            environment.obs_manager.obs_config["save_dir"] = environment.save_dir
            resume_path = str(Path(environment.resume_manifest_path()).resolve())
        environment.resume_manifest_path = MethodType(lambda self: resume_path, environment)
        environment.take_action_batch = MethodType(take_action_batch, environment)
        environment.get_obs_batch = MethodType(get_obs_batch, environment)
        return environment
