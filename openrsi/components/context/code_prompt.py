# Copyright 2026 PyRUA-Lean Contributors. Licensed under Apache-2.0.
# Adapted by OpenRSI; see licenses/PyRUA-Lean-NOTICE.txt.
from __future__ import annotations

from typing import Any

from openrsi.components.context.code_policy import api_reference, knowledge_text
from openrsi.components.tools.python_cells.adapters import RobotAdapter, get_adapter
from openrsi.components.tools.python_cells.cells import arm_contract, robot_words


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
    return "\n\n".join(
        [
            contract.rstrip(),
            "# API reference (the `robo` object)\n\n" + reference,
            knowledge_text(adapter.knowledge, primitives=primitives).strip(),
            card.render(),
            *(
                ["# Experiment instructions\n\n" + instructions.strip()]
                if instructions.strip()
                else []
            ),
        ]
    )
