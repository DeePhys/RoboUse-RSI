"""Existing RoboDojo recovery-plan rules, separate from native control."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

import numpy as np

from robouse_rsi.config.intervention import rules_for
from robouse_rsi.core.errors import PrimitiveExecutionError


class RoboDojoPlanRules:
    def _require_cartesian(self) -> None:
        if self._cartesian_blocked:
            raise PrimitiveExecutionError(
                "this intervention has already had a Cartesian command fail from this arm "
                "configuration; move_to, nudge, lift, rotate and retreat are refused for the "
                "rest of it. What remains: open the fingers, or hand back to the policy.",
                reason="servo_missed",
            )

    def _is_visited(self, side: str, target: np.ndarray) -> bool:
        """Was this point reached under the policy's own power this episode?

        A move back to somewhere the arm has already been is not a leap of
        faith, so it is exempt from the single-step distance cap -- the same
        rule RoboCasa's re-stage point uses.  ``_act_log`` records the ee pose
        at the end of every policy chunk (``env_service_robodojo.harness_advance``).
        """
        key = f"{side}_ee_pose"
        for entry in self._act_log:
            pose = entry.get(key)
            if not pose:
                continue
            if float(np.linalg.norm(np.asarray(pose[:3], dtype=np.float64) - target)) <= 0.08:
                return True
        take = self._takeover_pose or {}
        held = (take.get(side) or {}).get("pose")
        if held and float(np.linalg.norm(np.asarray(held[:3], dtype=np.float64) - target)) <= 0.08:
            return True
        return False

    def _plan_gate(self, plan: Sequence[Any]) -> tuple[int, str] | None:
        """Validate controller faults and explicitly enabled strategy rules."""
        steps = [st if isinstance(st, dict) else {} for st in plan]
        ops = [str(st.get("op")) for st in steps]

        if self._cartesian_blocked or self._window_faults > 0:
            for i, op in enumerate(ops):
                if op not in ("gripper", "policy"):
                    return i, (
                        "a step in this intervention already missed, overshot or was clipped; "
                        "from that arm configuration further Cartesian moves (move_to, nudge, "
                        "lift, rotate, retreat) fail the same way and are refused for the rest "
                        "of this intervention. Open the fingers if they are shut on nothing, "
                        "hand back one chunk, or end the intervention as fixed."
                    )

        for i, op in enumerate(ops):
            if op != "policy":
                continue
            if rules_for(self).require_repair_before_policy and i == 0:
                return i, (
                    "a plan may not start with a policy step: hand control back only after you "
                    "have repaired something yourself. Put the move_to / nudge / gripper / "
                    "rotate that fixes the fault first, then the policy step."
                )
            if rules_for(self).require_repair_before_policy and i > 0 and ops[i - 1] == "policy":
                return i, (
                    "two policy steps in a row are not allowed: each hand-back has to be earned "
                    "by a repair of your own. Merge them into one policy step with "
                    '"chunks": 2, or put a repair between them.'
                )

        for i, st in enumerate(steps):
            if ops[i] != "gripper":
                continue
            state = str(st.get("state") or st.get("action") or "")
            if state not in ("close", "grasp", "shut"):
                continue
            if (
                rules_for(self).require_policy_before_close
                and self._round_policy_chunks <= 0
                and "policy" not in ops[:i]
            ):
                return i, (
                    "the first repair is to place the open fingers on a good line and hand back "
                    "to the policy for the close; a manual close is allowed only after a "
                    "hand-back in this intervention has failed. Replace the close with a policy "
                    "step, or re-stage and hand back."
                )
            if rules_for(self).require_lift_after_close and "lift" not in ops[i + 1 :]:
                return i, (
                    "a manual close must be followed by a lift in the same plan so the grasp is "
                    'verified before anything else happens; add {"op": "lift", "dz": 0.04, '
                    '"gripper": "hold"} after it.'
                )
        return None
