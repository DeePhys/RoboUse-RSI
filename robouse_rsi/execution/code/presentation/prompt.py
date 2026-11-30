# Copyright 2026 PyRUA-Lean Contributors. Licensed under Apache-2.0.
# Adapted by RoboUse-RSI; see THIRD_PARTY_NOTICES.md#pyrua-lean.
from __future__ import annotations

from typing import Any

from robouse_rsi.execution.code.presentation.policy import api_reference, knowledge_text
from robouse_rsi.execution.code.primitives.adapters import RobotAdapter, get_adapter
from robouse_rsi.execution.code.primitives.cells import arm_contract, robot_words


def build_prompt(
    arm: str,
    card: Any,
    *,
    budget_s: int,
    max_programs: int | None,
    images: str = "on-motion",
    feedback: str = "rich",
    guides: bool = False,
    budget_mode: str = "wall",
    adapter: RobotAdapter | None = None,
    primitives: str = "full",
    instructions: str = "",
    prompt_file: str | None = None,
) -> str:
    """The code arm's prompt: contract, API reference, knowledge, task card.

    ``primitives="no-vla"`` renders the reference and the knowledge without
    the robot's VLA primitives and names only the remaining services.
    """

    adapter = adapter or get_adapter(getattr(card, "robot", "robodojo_xpl_rgb"))
    contract = arm_contract(
        arm,
        budget_s=budget_s,
        max_env_steps=card.max_env_steps,
        max_programs=max_programs,
        images=images,
        feedback=feedback,
        guides=guides,
        budget_mode=budget_mode,
        robot=robot_words(adapter, primitives),
    )
    reference = api_reference(adapter.robot_cls, primitives=primitives)
    sections = {
        "execution": contract.rstrip(),
        "api": "# API reference (the `robo` object)\n\n" + reference,
        "knowledge": knowledge_text(adapter.knowledge, primitives=primitives).strip(),
        "task": card.render(),
    }
    if prompt_file is None:
        prompt = "\n\n".join(sections.values())
    else:
        from robouse_rsi.config.prompt_sources import render_prompt

        prompt = render_prompt(prompt_file, sections)
    if instructions.strip():
        prompt += "\n\n# Experiment instructions\n\n" + instructions.strip()
    return prompt
