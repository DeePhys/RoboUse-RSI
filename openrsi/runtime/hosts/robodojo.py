# Adapted from RoboICL (MIT), commit 17b379a6deea33f71bd31e05bd60d1daf627acfb.
# See licenses/RoboICL-MIT.txt; runtime implementation is owned by OpenRSI.
"""Thin adapter that runs one exact layout against the shared RoboDojo environment."""

from __future__ import annotations

import importlib
import inspect
import os
import sys
import traceback
import types
from pathlib import Path

from openrsi.integrations.benchmarks.dependencies import ROBODOJO
from openrsi.runtime.hosts.robodojo_imports import configure_imports


class _OfflineClient:
    def __init__(self, *args, **kwargs):
        pass

    def call(self, *, func_name, **kwargs):
        if func_name != "reset":
            raise RuntimeError(f"Capture-only client does not implement {func_name}")
        return None

    def close(self):
        return None


def run_from_options(args) -> int:
    if getattr(args, "rollout", "policy") == "hexashell":
        if getattr(args, "runtime_backend", "eval") != "eval":
            raise ValueError("HexaShell currently requires the eval backend (native joint controller)")
        if args.agent_config is None:
            raise ValueError("hexashell rollout requires --agent-config")
        args.agent_config = args.agent_config.resolve()
        # Validate the workflow and frozen profile before starting Isaac Sim.
        from openrsi.config.hexashell import HexaShellConfig
        from openrsi.integrations.hexashell.source import activate, profile
        from openrsi.methods.registry import builtin_methods

        hexa = HexaShellConfig.load(args.agent_config)
        builtin_methods().build(hexa.method, context_kind="shell")
        activate(hexa.source_root)
        profile(hexa.source_root, args.task)
    if getattr(args, "rollout", "policy") == "pyrualean":
        from openrsi.config.pyrualean import PyRUALeanConfig
        from openrsi.integrations.pyrualean.source import verify_source
        from openrsi.methods.registry import builtin_methods

        if getattr(args, "runtime_backend", "eval") != "eval":
            raise ValueError("PyRUA-Lean requires the native eval backend")
        if args.agent_config is None:
            raise ValueError("pyrualean rollout requires --agent-config")
        args.agent_config = args.agent_config.resolve()
        pyrua = PyRUALeanConfig.load(args.agent_config)
        builtin_methods().build(pyrua.method, context_kind="native_policy")
        verify_source(pyrua.source_root)
    if getattr(args, "runtime_backend", "eval") == "steppable":
        from openrsi.runtime.hosts.robodojo_steppable import run_from_options as run_steppable

        return run_steppable(args)
    os.environ["PATH"] = str(Path(sys.executable).parent) + os.pathsep + os.environ.get("PATH", "")
    if getattr(args, "rollout", "policy") == "agent":
        if args.agent_config is None:
            raise ValueError("agent rollout requires --agent-config")
        args.agent_config = args.agent_config.resolve()
    configure_imports("sim")
    from isaaclab.app import AppLauncher

    data_root = args.data_root.expanduser().resolve()
    results_root = args.results_root.expanduser().resolve()
    assets = data_root / "Assets"
    layout = (
        assets / "Eval_Layout/RoboDojo/arx_x5" / str(args.seed) / f"{args.task}_{args.layout}.json"
    )
    if not layout.is_file():
        raise FileNotFoundError(layout)
    results_root.mkdir(parents=True, exist_ok=True)

    # ``env.global_configs`` snapshots these roots at import time.  The
    # launcher normally exports them, but this direct adapter is also a
    # supported entry point (for capture-only and one-layout debugging), so
    # set them before importing any RoboDojo runtime module.  Changing cwd is
    # not sufficient because EVAL_RESULT_PATH is absolute in global_configs.
    os.environ["OPENRSI_DATA_ROOT"] = str(data_root)
    os.environ["OPENRSI_RESULTS_ROOT"] = str(results_root)
    os.chdir(results_root)

    # Configure the clean submodule before any RoboDojo module copies these globals.
    global_configs = importlib.import_module("env.global_configs")
    global_configs.ASSETS_PATH = str(assets)
    global_configs.OBJECTS_PATH = str(assets / "Object/RoboDojo")
    global_configs.ROBOTS_PATH = str(assets / "Robots")

    import faulthandler

    from openrsi.runtime.hosts.kit_args import isolated_kit_arguments

    faulthandler.dump_traceback_later(60, repeat=True)
    try:
        with isolated_kit_arguments():
            app_launcher = AppLauncher(args)
    finally:
        faulthandler.cancel_dump_traceback_later()
    simulation_app = app_launcher.app
    env = None
    exit_code = 0
    stage = "import RoboDojo runtime"
    try:
        from omegaconf import OmegaConf

        eval_env_module = importlib.import_module("src.eval_client.eval_env")
        if args.capture_only or args.rollout in ("agent", "hexashell", "pyrualean"):
            # EvalEnv constructs its transport in __init__, before the adapter
            # can replace env.model_client. Inject the no-op client at that one
            # owned boundary so capture-only never waits for a policy server.
            eval_env_module.WsModelClient = _OfflineClient
        from utils.load_file import load_yaml
        from utils.pipeline_utils import process_config, process_randomization

        from openrsi.integrations.benchmarks.loading import create_environment

        registry = importlib.import_module("task.RoboDojo.task_registry")
        stage = "assemble RoboDojo configuration"
        env_cfg_root = ROBODOJO / "env_cfg"
        base = load_yaml(env_cfg_root / "arx_x5.yml")
        eval_cfg = dict(base)
        eval_cfg.update(
            task_name=args.task,
            num_envs=1,
            device_id=0,
            eval_batch=False,
            policy_name=args.policy_name,
            additional_info="action_type=joint" if args.rollout in ("supervised", "hexashell", "pyrualean") else "action_type=ee",
            seed=args.seed,
            physx_monitor_enabled=False,
            eval_num=1,
        )
        deploy_cfg = {
            "policy_name": args.policy_name,
            "port": args.port,
            "host": args.host,
            "protocol": "http",
            "policy_server_url": f"http://{args.host}:{args.port}",
            "evaluation_id": os.environ.setdefault(
                "ROBODOJO_RUN_ID", __import__("uuid").uuid4().hex
            ),
            "trial_id": f"{args.task}-{os.environ['ROBODOJO_RUN_ID']}",
            "action_case_id": f"{args.task}_case",
            "repeat_index": None,
        }
        task_config = registry.task_config_path(ROBODOJO / "task/RoboDojo/config", args.task)
        env_cfg = OmegaConf.create(
            {
                "sim": load_yaml(env_cfg_root / "sim" / f"{eval_cfg['config']['sim']}.yml"),
                "scene": load_yaml(env_cfg_root / "scene" / f"{eval_cfg['config']['scene']}.yml"),
                "camera": load_yaml(
                    env_cfg_root / "camera" / f"{eval_cfg['config']['camera']}.yml"
                ),
                "robot": load_yaml(env_cfg_root / "robot" / f"{eval_cfg['config']['robot']}.yml"),
                "task_env": load_yaml(task_config),
                "eval_cfg": eval_cfg,
                "deploy_cfg": deploy_cfg,
            }
        )
        if args.rollout == "agent":
            # Public depth and calibration are required by back_project. The
            # benchmark default is RGB-only, even when cameras are enabled.
            for camera in ("cam_head", "cam_left_wrist", "cam_right_wrist"):
                OmegaConf.update(
                    env_cfg,
                    f"camera.annotator.{camera}.distance_to_image_plane_capture",
                    {"type": "distance_to_image_plane", "device": "cpu"},
                    force_add=True,
                )
            for field in ("depth", "intrinsic_matrix", "extrinsic_matrix"):
                OmegaConf.update(env_cfg, f"eval_cfg.observation.vision.{field}", True, force_add=True)
        env_cfg = process_randomization(env_cfg)
        env_cfg, _ = process_config(env_cfg, task_name=args.task)
        OmegaConf.update(env_cfg, "sim.scene.num_envs", 1, force_add=True)
        OmegaConf.update(env_cfg, "eval_cfg.num_envs", 1, force_add=True)
        env_cfg.sim.seed = [args.seed] if args.rollout in ("hexashell", "pyrualean") else [0]
        OmegaConf.update(
            env_cfg,
            "camera.default_frequency",
            eval_cfg["observation"].get("collect_freq", 0),
            force_add=True,
        )
        stage = "create RoboDojo environment"
        env = create_environment("robodojo", config=env_cfg, app=simulation_app)

        # Upstream currently enumerates matching files and may renumber gaps.
        # Replace that lookup with the exact public layout ID selected by the CLI.
        stage = "bind exact layout"
        env.seed_manager.seed_info = {args.layout: {"scene_layout": str(layout)}}
        env.seed_manager.seed_list = [args.layout]
        env.seed_manager.st_idx = 0
        env.seed_manager.ed_idx = 1
        env.seed_manager.idx = 0
        env.env_seeds = [args.layout]
        if args.capture_only:
            env.model_client = _OfflineClient()
        stage = "reset task scene"
        env.reset(seed=[args.layout])

        if args.rollout == "pyrualean":
            from openrsi.runtime.pyrualean import run_native

            if args.max_steps is not None:
                if args.max_steps <= 0:
                    raise ValueError("max_steps must be positive")
                env.step_lim = min(env.step_lim, args.max_steps)
            stage = "run PyRUA-Lean workflow"
            run_native(env, args.agent_config, results_root / "pyrualean", task=args.task,
                       capture_only=args.capture_only)
            return 0

        if args.rollout == "hexashell":
            from openrsi.runtime.hexashell import run_native

            if args.max_steps is not None:
                if args.max_steps <= 0:
                    raise ValueError("max_steps must be positive")
                env.step_lim = min(env.step_lim, args.max_steps)
            stage = "run HexaShell workflow"
            run_native(env, args.agent_config, results_root / "hexashell", task=args.task,
                capture_only=args.capture_only)
            return 0

        if args.capture_only:
            from openrsi.runtime.validation.camera import run

            stage = "capture camera probe"
            run(env)
            return 0

        from openrsi.runtime.icl_rollout import eval_one_episode
        from openrsi.runtime.service_rollout import run_episode

        def owned_rollout(instance):
            return run_episode(instance, instance.model_client, eval_one_episode)

        if args.rollout == "icl":
            env.eval_one_episode = types.MethodType(owned_rollout, env)
        if args.rollout == "supervised":
            from openrsi.runtime.recovery.robodojo_supervision import RoboDojoSupervision
            from openrsi.runtime.supervised_rollout import run_episode as supervised_episode

            def supervised(instance):
                bridge = RoboDojoSupervision(instance)
                return run_episode(instance, instance.model_client, lambda wrapped, client:
                    supervised_episode(wrapped, client, bridge,
                        directory=results_root / "supervision", model=args.review_model,
                        window_chunks=args.window_chunks,
                        reviewer_config=getattr(args, "reviewer_config", None)))

            env.eval_one_episode = types.MethodType(supervised, env)
        if getattr(args, "max_steps", None) is not None:
            if args.max_steps <= 0:
                raise ValueError("max_steps must be positive")
            env.step_lim = min(env.step_lim, args.max_steps)
        if args.rollout == "agent":
            from openrsi.runtime.hosts.robodojo_agent import run

            stage = "run configured agent workflow"
            run(env, args.agent_config, results_root / "agent", layout=args.layout)
            return 0
        stage = "run evaluation"
        env.run_eval()
        return 0
    except BaseException:
        exit_code = 1
        print(f"OpenRSI benchmark adapter failed during: {stage}", file=sys.stderr, flush=True)
        traceback.print_exc()
        raise
    finally:
        if env is not None:
            try:
                env.model_client.close()
            except Exception:
                pass
            try:
                env.close()
            except Exception:
                pass
        close_parameters = inspect.signature(simulation_app.close).parameters
        if "exit_code" in close_parameters or any(
            p.kind is inspect.Parameter.VAR_KEYWORD for p in close_parameters.values()
        ):
            simulation_app.close(exit_code=exit_code)
        else:
            simulation_app.close()
