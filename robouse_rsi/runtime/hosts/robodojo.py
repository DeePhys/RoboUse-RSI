# Adapted from RoboICL (MIT), commit 17b379a6deea33f71bd31e05bd60d1daf627acfb.
# See licenses/RoboICL-MIT.txt; runtime implementation is owned by RoboUse-RSI.
"""Thin adapter that runs one exact layout against the shared RoboDojo environment."""

from __future__ import annotations

import importlib
import inspect
import json
import os
import sys
import traceback
from pathlib import Path

from robouse_rsi.integrations.benchmarks.dependencies import ROBODOJO
from robouse_rsi.runtime.hosts.robodojo_imports import configure_imports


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
    from robouse_rsi.config.benchmark_runtime import validate_runtime

    validate_runtime()
    if getattr(args, "reviewer_config", None) is not None:
        args.reviewer_config = args.reviewer_config.expanduser().resolve()
    roboprobe = getattr(args, "rollout", "policy") in ("motion_joint", "motion_eef")
    if getattr(args, "rollout", "policy") == "hexashell":
        if getattr(args, "runtime_backend", "eval") != "eval":
            raise ValueError(
                "HexaShell currently requires the eval backend (native joint controller)"
            )
        if args.agent_config is None:
            raise ValueError("hexashell rollout requires --agent-config")
        args.agent_config = args.agent_config.resolve()
        # Validate the workflow and frozen profile before starting Isaac Sim.
        from robouse_rsi.config.hexashell import HexaShellConfig
        from robouse_rsi.config.shell_profiles import activate, profile
        from robouse_rsi.orchestration.registry import builtin_workflows

        hexa = HexaShellConfig.load(args.agent_config)
        builtin_workflows().build(hexa.method, context_kind="shell")
        activate(hexa.source_root)
        profile(hexa.source_root, args.task)
    if getattr(args, "rollout", "policy") in ("pyrualean", "robot_cells"):
        from robouse_rsi.config.pyrualean import PyRUALeanConfig
        from robouse_rsi.config.python_cells_source import verify_source
        from robouse_rsi.orchestration.registry import builtin_workflows

        if getattr(args, "runtime_backend", "eval") != "eval":
            raise ValueError("PyRUA-Lean requires the native eval backend")
        if args.agent_config is None:
            raise ValueError("pyrualean rollout requires --agent-config")
        args.agent_config = args.agent_config.resolve()
        if args.rollout == "robot_cells":
            from robouse_rsi.config.robot_cells import RobotCellsConfig as PyRUALeanConfig
            from robouse_rsi.config.robot_cells import source_record as verify_source
        pyrua = PyRUALeanConfig.load(args.agent_config)
        builtin_workflows().build(pyrua.method, context_kind="native_policy")
        verify_source()
    if getattr(args, "runtime_backend", "eval") == "steppable":
        if roboprobe:
            raise ValueError("RoboProbe requires --runtime-backend eval")
        from robouse_rsi.runtime.hosts.robodojo_steppable import run_from_options as run_steppable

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
    from robouse_rsi.integrations.benchmarks.robodojo.materials import validate_layout_visual_assets

    validate_layout_visual_assets(data_root, json.loads(layout.read_text()))
    results_root.mkdir(parents=True, exist_ok=True)

    # ``env.global_configs`` snapshots these roots at import time.  The
    # launcher normally exports them, but this direct adapter is also a
    # supported entry point (for capture-only and one-layout debugging), so
    # configure them before importing task modules that copy asset globals.
    os.environ["ROBOUSE_RSI_DATA_ROOT"] = str(data_root)
    os.environ["ROBOUSE_RSI_RESULTS_ROOT"] = str(results_root)
    if roboprobe:
        from robouse_rsi.runtime.hosts.motion.host import prepare_environment_paths

        prepare_environment_paths(ROBODOJO, results_root, os.environ)
    os.chdir(results_root)

    from robouse_rsi.integrations.benchmarks.robodojo.factory import configure_assets

    configure_assets(data_root)

    import faulthandler

    from env.camera_manager.capture.render_sync import add_zero_delay_kit_args

    from robouse_rsi.runtime.hosts.kit_args import isolated_kit_arguments

    # The upstream capture fence needs these startup settings to return the
    # current physics frame. Apply before AppLauncher reads Kit's update order.
    add_zero_delay_kit_args(args)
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
        from utils.load_file import load_yaml
        from utils.pipeline_utils import process_config, process_randomization

        from robouse_rsi.integrations.benchmarks.loading import create_environment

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
            additional_info=(
                "action_type=joint"
                if args.rollout in ("supervised", "hexashell", "pyrualean", "robot_cells")
                or roboprobe
                else "action_type=ee"
            ),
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
                OmegaConf.update(
                    env_cfg, f"eval_cfg.observation.vision.{field}", True, force_add=True
                )
        env_cfg = process_randomization(env_cfg)
        env_cfg, _ = process_config(env_cfg, task_name=args.task)
        OmegaConf.update(env_cfg, "sim.scene.num_envs", 1, force_add=True)
        OmegaConf.update(env_cfg, "eval_cfg.num_envs", 1, force_add=True)
        env_cfg.sim.seed = (
            [args.seed] if args.rollout in ("hexashell", "pyrualean", "robot_cells") else [0]
        )
        OmegaConf.update(
            env_cfg,
            "camera.default_frequency",
            eval_cfg["observation"].get("collect_freq", 0),
            force_add=True,
        )
        stage = "create RoboDojo environment"
        client_options = (
            {"client_factory": _OfflineClient}
            if args.capture_only
            or args.rollout in ("agent", "hexashell", "pyrualean", "robot_cells")
            or roboprobe
            else {}
        )
        env = create_environment(
            "robodojo",
            config=env_cfg,
            app=simulation_app,
            results_root=results_root,
            **client_options,
        )

        # Upstream currently enumerates matching files and may renumber gaps.
        # Replace that lookup with the exact public layout ID selected by the CLI.
        stage = "bind exact layout"
        env.seed_manager.seed_info = {args.layout: {"scene_layout": str(layout)}}
        env.seed_manager.seed_list = [args.layout]
        env.seed_manager.st_idx = 0
        env.seed_manager.ed_idx = 1
        env.seed_manager.idx = 0
        env.env_seeds = [args.layout]
        stage = "reset task scene"
        env.reset(seed=[args.layout])

        if args.rollout in ("pyrualean", "robot_cells"):
            if args.rollout == "robot_cells":
                from robouse_rsi.execution.code.cells.controller import run_native
            else:
                from robouse_rsi.execution.code.native.pyrualean import run_native

            if args.max_steps is not None:
                if args.max_steps <= 0:
                    raise ValueError("max_steps must be positive")
                env.step_lim = min(env.step_lim, args.max_steps)
            stage = "run PyRUA-Lean workflow"
            run_native(
                env, args.agent_config, results_root, task=args.task, capture_only=args.capture_only
            )
            return 0

        if args.rollout == "hexashell":
            from robouse_rsi.execution.code.shell.controller import run_native

            if args.max_steps is not None:
                if args.max_steps <= 0:
                    raise ValueError("max_steps must be positive")
                env.step_lim = min(env.step_lim, args.max_steps)
            stage = "run HexaShell workflow"
            run_native(
                env, args.agent_config, results_root, task=args.task, capture_only=args.capture_only
            )
            return 0

        if args.capture_only:
            from robouse_rsi.runtime.validation.camera import run

            stage = "capture camera probe"
            run(env)
            return 0

        from robouse_rsi.evaluation.runners.robodojo import bind_evaluation
        from robouse_rsi.execution.policies import rollout as policy_rollout
        from robouse_rsi.execution.policies.icl.rollout import eval_one_episode
        from robouse_rsi.execution.policies.service_rollout import run_episode

        def owned_rollout(instance, client):
            return run_episode(instance, client, eval_one_episode)

        if args.rollout == "icl":
            bind_evaluation(env, owned_rollout)
        elif args.rollout == "policy":
            bind_evaluation(
                env, policy_rollout.eval_one_episode, policy_rollout.eval_one_episode_batch
            )
        experiment_output = None
        experiment_spec = None
        if args.rollout in {"supervised", "agent", "motion_joint", "motion_eef"}:
            from robouse_rsi.config.experiment import experiment_identity
            from robouse_rsi.runtime.launch.run_paths import run_directory

            experiment_spec = {
                "benchmark": "robodojo",
                "task": args.task,
                "seed": args.seed,
            }
            if args.rollout == "supervised" or roboprobe:
                experiment_spec["method"] = (
                    args.rollout.replace("_", "-") if roboprobe else "supervised-policy"
                )
                naming_config = {"experiment": experiment_spec}
            else:
                from robouse_rsi.config.documents import load_mapping

                naming_config = load_mapping(args.agent_config)
                experiment_spec = {**naming_config.get("experiment", {}), **experiment_spec}
                naming_config = {**naming_config, "experiment": experiment_spec}
            if getattr(args, "experiment_name", None):
                experiment_spec["name"] = args.experiment_name
            experiment_output = run_directory(experiment_identity(naming_config), results_root)
            print(f"Experiment output: {experiment_output}", flush=True)
        if roboprobe:
            from robouse_rsi.runtime.hosts.motion.host import bind_rollout

            env._robouse_rsi_motion_directory = experiment_output
            env._robouse_rsi_experiment = experiment_spec
            bind_rollout(env, args.rollout)
        if args.rollout == "supervised":
            from robouse_rsi.execution.recovery.robodojo_supervision import (
                RoboDojoSupervision,
            )
            from robouse_rsi.runtime.runners.window_supervision import (
                run_episode as supervised_episode,
            )

            def supervised(instance, client):
                bridge = RoboDojoSupervision(instance)
                return supervised_episode(
                    instance,
                    client,
                    bridge,
                    directory=experiment_output,
                    experiment=experiment_spec,
                    model=args.review_model,
                    window_chunks=args.window_chunks,
                    reviewer_config=getattr(args, "reviewer_config", None),
                    task=args.task,
                )

            bind_evaluation(env, supervised)
        if getattr(args, "max_steps", None) is not None:
            if args.max_steps <= 0:
                raise ValueError("max_steps must be positive")
            env.step_lim = min(env.step_lim, args.max_steps)
            if roboprobe:
                env._robouse_rsi_step_limit = int(args.max_steps)
        if args.rollout == "agent":
            from robouse_rsi.runtime.hosts.robodojo_agent import run

            stage = "run configured agent workflow"
            run(
                env,
                args.agent_config,
                experiment_output,
                layout=args.layout,
                experiment=experiment_spec,
            )
            return 0
        stage = "run evaluation"
        env.run_eval()
        if getattr(env, "_robouse_rsi_motion_error", None) is not None:
            raise env._robouse_rsi_motion_error
        if args.rollout == "supervised":
            from robouse_rsi.runtime.recording import ExperimentRecorder, collect_native_video

            recording = ExperimentRecorder(experiment_output, attach=True)
            collect_native_video(recording.episode(), env.save_dir)
        return 0
    except BaseException:
        exit_code = 1
        print(f"RoboUse-RSI benchmark adapter failed during: {stage}", file=sys.stderr, flush=True)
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
