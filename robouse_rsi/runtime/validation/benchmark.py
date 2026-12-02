"""Real scene/reset/observation/action checks; no model requests or task-score claim."""

import json
import os
import sys
import traceback
from dataclasses import asdict
from pathlib import Path

from robouse_rsi.config.paths import benchmark_root
from robouse_rsi.core.types import Action, ActionChunk
from robouse_rsi.integrations.benchmarks.loading import load_benchmark


def run(name, output, *, task=None, steps=3, seed=0):
    import numpy as np
    from PIL import Image

    if steps < 1:
        raise ValueError("steps must be positive")
    output = Path(output).resolve()
    output.mkdir(parents=True, exist_ok=True)
    report = {
        "benchmark": name,
        "python": sys.executable,
        "seed": seed,
        "model_requests": 0,
        "passed": False,
    }
    session = None
    previous = Path.cwd()
    stage = "configuration"
    try:
        if name == "robotwin":
            from robouse_rsi.integrations.benchmarks.robotwin import reset_options

            task = task or "handover_block"
            settings = {"task_name": task}
            reset = reset_options(task, seed=seed)
            # Native RoboTwin uses relative asset and configuration paths.
            os.chdir(benchmark_root(name))
        elif name == "robocasa":
            os.environ.setdefault("MUJOCO_GL", "egl")
            from robosuite.controllers import load_composite_controller_config

            task = task or "OpenSingleDoor"
            settings = {
                "env_name": task,
                "robots": "PandaOmron",
                "controller_configs": load_composite_controller_config(robot="PandaOmron"),
                "has_renderer": False,
                "has_offscreen_renderer": True,
                "use_camera_obs": True,
                "camera_names": ["robot0_agentview_left"],
                "camera_heights": 128,
                "camera_widths": 128,
                "seed": seed,
                "layout_and_style_ids": [(0, 0)],
                "generative_textures": None,
                "randomize_cameras": False,
            }
            reset = {}
        else:
            raise ValueError("Use the RoboDojo capture-only entry for Isaac Sim")
        report["task"] = task
        stage = "load_benchmark"
        session = load_benchmark(name, settings=settings)
        stage = "reset"
        observation = session.reset(**reset)
        observations = []
        receipts = []
        for step in range(steps + 1):
            stage = f"observe:{step}"
            if observation.step != step:
                raise ValueError(f"Observation step mismatch: {observation.step} != {step}")
            images = {}
            for camera, pixels in observation.images.items():
                array = np.asarray(pixels)
                if (
                    array.ndim != 3
                    or array.shape[-1] != 3
                    or not np.isfinite(array).all()
                    or array.max() <= 0
                ):
                    raise ValueError(f"Invalid RGB observation: {camera}, {array.shape}")
                images[camera] = {"shape": list(array.shape), "mean": float(array.mean())}
                if step in (0, steps):
                    Image.fromarray(array.astype(np.uint8)).save(output / f"{camera}_{step}.png")
            if not images:
                raise ValueError("No camera observations returned")
            observations.append(images)
            if step == steps:
                break
            stage = f"execute:{step}"
            value = (
                observation.robot_state["vector"]
                if name == "robotwin"
                else np.zeros(session.environment.action_dim)
            )
            receipt = session.execute(ActionChunk((Action("robot", "control", {"value": value}),)))
            if receipt.executed != 1:
                raise RuntimeError(f"Action not executed: {receipt}")
            receipts.append(asdict(receipt))
            observation = session.observe()
        report.update(
            passed=True,
            observations=observations,
            receipts=receipts,
            result=asdict(session.result()),
            action_schema=session.action_schema(),
        )
    except BaseException as exc:
        report.update(stage=stage, error_type=type(exc).__name__, error=str(exc))
        (output / "traceback.txt").write_text(traceback.format_exc())
        raise
    finally:
        try:
            if session is not None:
                session.close()
                report["closed"] = True
        except BaseException as exc:
            report.update(passed=False, close_error=str(exc))
            raise
        finally:
            os.chdir(previous)
            (output / "result.json").write_text(json.dumps(report, indent=2) + "\n")
    return report


def run_from_options(args):
    print(
        json.dumps(
            run(args.benchmark, args.output, task=args.task, steps=args.steps, seed=args.seed),
            indent=2,
        )
    )
    return 0
