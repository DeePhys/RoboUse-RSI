from __future__ import annotations

from typing import Any

import numpy as np

from robouse_rsi.config.execution.control.robocasa import (
    _BLOWUP_MOVE_TO_MAX_M,
    _BLOWUP_TASK_PREFIXES,
)
from robouse_rsi.config.orchestration.intervention import PlanRules, rules_for


class RoboCasaPlanRules:
    def _policy_step_gate(self, plan: Any) -> tuple[int, str] | None:
        """Apply the optional repair-before-policy strategy."""
        for i, raw in enumerate(plan):
            if not isinstance(raw, dict) or str(raw.get("op")) != "policy":
                continue
            prev = plan[i - 1] if i > 0 else None
            prev_op = str(prev.get("op")) if isinstance(prev, dict) else None
            if rules_for(self).require_repair_before_policy and prev_op is None:
                return (
                    i,
                    "a plan may not start with a policy step: hand control "
                    "back only after you have repaired something yourself. "
                    "Put the move_to / nudge / gripper / rotate that fixes "
                    "the fault first, then the policy step.",
                )
            if rules_for(self).require_repair_before_policy and prev_op == "policy":
                return (
                    i,
                    "two policy steps in a row are not allowed: each "
                    "hand-back has to be earned by a repair of your own in "
                    "between. If the previous hand-back did not help, change "
                    "something yourself before trying it again.",
                )
        return None


def _repair_gate_check(
    task: str,
    plan,
    policy_chunks_so_far: int,
    faults_this_window: int,
    eef_pos=None,
    resolve_xyz=None,
    rules: PlanRules = PlanRules(),
):
    """Return (step_index, message) to reject the whole plan; None to accept it.

    Optional PnP strategy rules require a policy attempt before closing and/or a
    verifying lift. Controller fault lockouts and fixture motion limits apply
    independently of these strategy switches.
    """
    ops = [str(st.get("op")) for st in plan if isinstance(st, dict)]
    if faults_this_window > 0:  # preserve controller fault lockout
        for i, op in enumerate(ops):
            if op not in ("gripper", "policy"):
                return i, (
                    "a step in this intervention already missed, overshot or was clipped; "
                    "from that arm configuration further Cartesian moves (move_to, nudge, lift, "
                    "rotate, retreat) fail the same way and are refused for the rest of this "
                    "intervention. Open the fingers if they are shut on nothing, hand back one "
                    "chunk, or end the intervention as fixed."
                )
    if str(task).startswith("PnP"):
        for i, st in enumerate(plan):
            if not isinstance(st, dict) or str(st.get("op")) != "gripper":
                continue
            state = str(st.get("state") or st.get("action") or "")
            if state != "close":
                continue
            if (
                rules.require_policy_before_close
                and policy_chunks_so_far <= 0
                and "policy" not in ops[:i]
            ):
                return i, (
                    "on a pick-and-place task the first repair is to place the open fingers on a "
                    "good line and hand back to the policy for the close; a manual close is "
                    "allowed only after a hand-back in this intervention has failed. Replace the "
                    "close with a policy step, or restage and hand back."
                )
            if rules.require_lift_after_close and "lift" not in ops[i + 1 :]:
                return i, (
                    "a manual close must be followed by a lift in the same plan so the grasp is "
                    'verified before anything else happens; add {"op": "lift", '
                    '"dz": 0.04, "gripper": "hold"} after it.'
                )
    if (
        str(task).startswith(_BLOWUP_TASK_PREFIXES)
        and eef_pos is not None
        and resolve_xyz is not None
    ):
        current_position = np.asarray(eef_pos, dtype=np.float64)
        for i, st in enumerate(plan):
            if not isinstance(st, dict) or str(st.get("op")) != "move_to":
                continue
            try:
                xyz, _ = resolve_xyz(st.get("target"))
            except Exception:
                continue
            distance_m = float(np.linalg.norm(np.asarray(xyz, dtype=np.float64) - current_position))
            if distance_m > _BLOWUP_MOVE_TO_MAX_M:
                return i, (
                    f"on this fixture the Cartesian controller is unstable far from the current "
                    f"pose: a move_to of {distance_m * 100:.0f} cm is refused (limit {_BLOWUP_MOVE_TO_MAX_M * 100:.0f} cm). "
                    "Use a short lift or nudge and hand back to the policy instead."
                )
            current_position = np.asarray(xyz, dtype=np.float64)
    return None
