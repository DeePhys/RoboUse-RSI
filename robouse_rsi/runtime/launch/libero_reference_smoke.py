"""Exercise an official robot adapter against a real simulator, without a model or task score."""

import contextlib
import importlib.metadata
import json


def pyrualean(args) -> dict:
    import numpy as np
    from PIL import Image
    from pyrualean.hosts.common import RpentBackend
    from pyrualean.hosts.rpent_libero import Cell, boot, dump_card
    from pyrualean.libero import LiberoRobot

    cell = Cell(
        "libero_10_swap", args.task, args.seed, max_episode_steps=10000, cuda_device=args.gpu
    )
    toolkit, daemons = boot(cell, args.output / "adapter", env_only=True)
    try:
        card = dump_card(toolkit, cell, args.output / "adapter")
        backend = RpentBackend(toolkit)
        robot = LiberoRobot(backend)
        steps_before = backend.env_steps()
        before = robot.state()
        images = {}
        for camera in ("agentview", "wrist"):
            image = robot.image(camera)
            pixels = np.asarray(image)
            if pixels.ndim != 3 or pixels.shape[2] != 3 or pixels.std() < 1:
                raise ValueError(f"Invalid {camera} RGB image: {pixels.shape}")
            Image.fromarray(pixels).save(args.output / f"{camera}.png")
            images[camera] = list(pixels.shape)
        robot.set_gripper(1.0, steps=2)
        after = robot.state()
        steps_after = backend.env_steps()
        if steps_before is None or steps_after is None or steps_after <= steps_before:
            raise ValueError(f"Native steps did not advance: {steps_before} -> {steps_after}")
        return {
            "instruction": card.task_language,
            "images": images,
            "state_before": str(before),
            "state_after": str(after),
            "step_before": steps_before,
            "step_after": steps_after,
            "native_success_after_smoke": bool(toolkit.solved()),
        }
    finally:
        with contextlib.suppress(Exception):
            toolkit.close()
        for daemon in reversed(daemons):
            with contextlib.suppress(Exception):
                daemon.stop()


def hexashell(args) -> dict:
    import numpy as np
    from hexashell.benches.libero.session import LiberoSession
    from hexashell.runtime.episode import Settings
    from PIL import Image

    class Records:
        dir = args.output

        @staticmethod
        def event(row):
            with (args.output / "events.jsonl").open("a") as stream:
                stream.write(json.dumps(row, default=lambda value: value.tolist()) + "\n")

        state = event

    session = LiberoSession(
        {"task_name": f"libero_10_swap_t{args.task}", "eval_seed": args.seed},
        python=str(args.sim_python),
        env_file=str(args.sim_env) if args.sim_env else None,
        egl_device=str(args.gpu),
    )
    try:
        session.open(Settings(sam3_url="", skills=False), Records(), lambda *values: None)
        card, _ = session.card(Settings(skills=False))
        (args.output / "card.md").write_text(card)
        images = {}
        for camera, pixels in session.start_pictures():
            pixels = np.asarray(pixels)
            if pixels.ndim != 3 or pixels.shape[2] != 3 or pixels.std() < 1:
                raise ValueError(f"Invalid {camera} RGB image: {pixels.shape}")
            Image.fromarray(pixels).save(args.output / f"{camera}.png")
            images[camera] = list(pixels.shape)
        if set(images) != {"agentview", "wrist"}:
            raise ValueError(f"Missing official camera: {images}")
        before = session.step
        session.dispatch("wait", (2,), {})
        if session.step <= before or session.step_limit != 520:
            raise ValueError(f"Native step budget did not advance correctly: {session.verdict}")
        return {
            "instruction": session.instruction,
            "images": images,
            "step_before": before,
            "step_after": session.step,
            "step_limit": session.step_limit,
            "native_success_after_smoke": session.verdict["success"],
        }
    finally:
        session.close()


def run(args):
    report = (pyrualean if args.method == "pyrualean" else hexashell)(args)
    report.update(
        method=args.method,
        suite="libero_10_swap",
        task=args.task,
        seed=args.seed,
        passed=True,
        kind="simulator_smoke_not_policy_evaluation",
    )
    report["packages"] = {name: importlib.metadata.version(name) for name in ("numpy", "pillow")}
    (args.output / "smoke.json").write_text(json.dumps(report, indent=2) + "\n")
