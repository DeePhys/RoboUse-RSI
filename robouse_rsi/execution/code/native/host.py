# Copyright 2026 PyRUA-Lean Contributors.
# SPDX-License-Identifier: Apache-2.0
# Adapted from PyRUA-Lean by RoboUse-RSI contributors.

from __future__ import annotations

import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

from robouse_rsi.execution.code.native.bridge import BridgeEnv
from robouse_rsi.execution.code.native.toolkit import CAMERAS, NativeBackend, NativeToolkit
from robouse_rsi.execution.code.presentation.policy import TaskCard
from robouse_rsi.execution.code.primitives.robodojo import _arm_state

ROBOT = "robodojo_xpl_rgb"


@dataclass
class Cell:
    suite: str
    task: str
    seed: int
    cuda_device: int = 0
    max_episode_steps: int = 10000


def _fmt(values):
    return "[" + ", ".join(f"{v:.3f}" for v in values) + "]"


def _opening(values):
    openings = np.asarray(values, dtype=float).reshape(-1)
    return float(openings[0]) if len(openings) else 0.0


def boot(cell, out_dir, *, bridge, env_only=False, **options):
    bridge.first_obs(30)
    sam3 = None
    if not env_only:
        from robouse_rsi.integrations.models.sam3_local import shared

        sam3 = shared(cuda_device=cell.cuda_device)
    toolkit = NativeToolkit(
        BridgeEnv(bridge),
        sam3,
        out_dir,
        verdict=lambda: bool((bridge.over or {}).get("success")),
        colour_only=True,
    )
    config = options.get("policy_config")
    if config is not None and getattr(config, "policy", None) is not None and not env_only:
        from robouse_rsi.execution.code.native.policy import PolicyPrimitives

        toolkit.policy_primitives = PolicyPrimitives(toolkit, config)
        toolkit._tools["pi0_pick"] = toolkit.policy_primitives.pick
    return toolkit, []


def make_backend(toolkit: NativeToolkit) -> NativeBackend:
    return NativeBackend(toolkit)


def dump_card(toolkit: NativeToolkit, cell: Cell, out_dir: Path, robot: str = ROBOT) -> TaskCard:
    """Write ``card.json`` plus the step-0 images and return the card.

    The same card as RPent's host writes: both arms' initial grasp points, gripper angles and
    openings, and the task's own native-action budget.  Nothing privileged.
    """

    record = toolkit.state.records[0]
    raw = record["state"]
    card_dir = out_dir / "card"
    card_dir.mkdir(exist_ok=True)
    images: dict[str, str] = {}
    for camera in CAMERAS:
        source = toolkit.state.artifact_path(f"{camera}.png", step=0)
        if source.is_file():
            target = card_dir / f"{camera}.png"
            shutil.copyfile(source, target)
            images[camera] = str(target)
    facts: dict[str, Any] = {}
    for arm in ("left", "right"):
        start = _arm_state(raw, arm)
        facts[f"{arm} arm initial grasp point [x, y, z]"] = f"{_fmt(start.tcp_pos)} m"
        facts[f"{arm} gripper initial pitch / yaw / roll"] = (
            f"{round(start.pitch)} / {round(start.yaw)} / {round(start.roll)} deg"
        )
        opening = _opening(raw.get(f"{arm}_ee_joint_state"))
        facts[f"{arm} gripper opening"] = f"{opening:.2f} (1 = open, 0 = closed)"
    try:
        budget = int(toolkit._status().get("step_limit"))
    except (TypeError, ValueError):
        budget = cell.max_episode_steps
    facts["native action budget"] = f"{budget} (a motion call spends one or more)"
    card = TaskCard(
        suite=cell.suite,
        task=cell.task,
        seed=cell.seed,
        task_language=record["instruction"],
        object_names=[],
        images=images,
        max_env_steps=budget,
        robot=robot,
        facts=facts,
    )
    (out_dir / "card.json").write_text(card.to_json() + "\n", encoding="utf-8")
    return card
