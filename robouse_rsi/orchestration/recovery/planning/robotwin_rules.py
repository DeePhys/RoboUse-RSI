from __future__ import annotations

from collections.abc import Mapping, Sequence
from copy import deepcopy
from typing import Any

import numpy as np

from robouse_rsi.config.execution.control.robotwin import (
    MOTION_MODE,
)
from robouse_rsi.config.orchestration.intervention import rules_for
from robouse_rsi.core.errors import PrimitiveExecutionError


class RoboTwinPlanRules:
    def _require_cartesian(self) -> None:
        if MOTION_MODE == "path":  # no lockout after a miss in path mode (the residual is reported)
            return
        if self._cartesian_blocked:
            raise PrimitiveExecutionError(
                "this intervention has already had a Cartesian command fail from this arm "
                "configuration; move_to, nudge, lift, rotate and retreat are refused for the "
                "rest of it. What remains: open the fingers, or hand back to the policy.",
                reason="servo_missed",
            )

    def _is_visited(self, side: str, target: np.ndarray) -> bool:
        """Was this point reached under the policy's own power this episode?
        Such a move is exempt from the single-step distance cap."""
        key = f"{side}_ee_pose"
        for entry in getattr(self, "_act_log", None) or []:
            pose = entry.get(key)
            if not pose:
                continue
            logged_pose = self._logged_pose(pose)
            if float(np.linalg.norm(logged_pose[:3] - target)) <= 0.08:
                return True
        held = ((self._takeover_pose or {}).get(side) or {}).get("pose")
        if held and float(np.linalg.norm(np.asarray(held[:3], dtype=np.float64) - target)) <= 0.08:
            return True
        return False

    @staticmethod
    def _raise_first_target(steps):
        for step in steps:
            for key in ("dxyz", "xyz"):
                position = step.get(key)
                if isinstance(position, (list, tuple)) and len(position) == 3:
                    step[key] = [float(position[0]), float(position[1]), float(position[2]) + 0.01]
                    return
            if isinstance(step.get("target"), Mapping) and "dz" in step["target"]:
                step["target"] = dict(step["target"], dz=float(step["target"]["dz"]) + 0.01)
                return
            if step.get("dz") is not None:
                step["dz"] = float(step["dz"]) + 0.01
                return

    def _plan_fix(self, plan: Sequence[Any]) -> tuple[list[dict[str, Any]], list[str]]:
        """Apply optional automatic recovery heuristics, returning a copy and revision reasons."""

        steps = deepcopy(list(plan))
        if not rules_for(self).rewrite_plans:
            return steps, []
        steps = [dict(st) if isinstance(st, Mapping) else {} for st in steps]
        notes: list[str] = []

        if self._cartesian_blocked or self._window_faults > 0:
            keep = [st for st in steps if str(st.get("op")) in ("gripper", "policy")]
            if len(keep) != len(steps):
                notes.append(
                    "a step of this intervention already missed, overshot or was clipped, so the "
                    "Cartesian steps were dropped from your plan and only the gripper / policy "
                    "steps ran. Rewind if you need to move the arm again."
                )
                steps = keep or [{"op": "policy", "chunks": 1}]

        signature = self._plan_sig(steps)
        if any(str(st.get("op")) != "policy" for st in steps):
            for attempt, previous_signature in self._failed_plan_sigs:
                if previous_signature == signature:
                    self._raise_first_target(steps)
                    notes.append(
                        f"this plan repeated attempt {attempt}, which failed; it was raised by 1 cm so "
                        "the retry is not identical. A centimetre is rarely the difference -- change "
                        "the approach, the arm or who makes the close yourself."
                    )
                    break

        # Grasp paradigm (user, rtG1 feedback): fingers WIDE open before the approach, then close.
        # A close with no open earlier in the plan while the hand is not already open gets an open
        # step put at the very start, so the approach is made with open fingers.
        opened = set()
        fixed: list[dict[str, Any]] = []
        for st in steps:
            op = str(st.get("op"))
            side = (
                str(st.get("arm") or self._active_arm()).lower()
                if hasattr(self, "_active_arm")
                else "right"
            )
            if op == "gripper" and str(st.get("state") or st.get("action") or "") in (
                "open",
                "release",
            ):
                opened.add(side)
            if (
                op == "gripper"
                and str(st.get("state") or st.get("action") or "") in ("close", "grasp", "shut")
                and side not in opened
            ):
                try:
                    already_open = float(self._grip_norm(side)) >= 0.8
                except Exception:
                    already_open = True
                if not already_open:
                    fixed.insert(0, {"op": "gripper", "state": "open", "arm": side})
                    opened.add(side)
                    notes.append(
                        f"the {side} fingers were not open, so an open step was put at the start of "
                        "your plan: approach with the fingers wide open, then close."
                    )
            fixed.append(st)
        steps = fixed

        out: list[dict[str, Any]] = []
        for i, st in enumerate(steps):
            out.append(st)
            op = str(st.get("op"))
            closes = (
                op == "gripper"
                and str(st.get("state") or st.get("action") or "") in ("close", "grasp", "shut")
            ) or (
                op in self._BIMANUAL_OPS
                and any(
                    self._is_close_value(st.get(k))
                    for k in ("gripper", "gripper_left", "gripper_right")
                )
            )
            if (
                closes
                and op != "lift_both"
                and not ({"lift", "lift_both"} & {str(x.get("op")) for x in steps[i + 1 :]})
            ):
                out.append(
                    {
                        "op": "lift",
                        "dz": 0.04,
                        "gripper": "hold",
                        **({"arm": st["arm"]} if st.get("arm") else {}),
                    }
                )
                notes.append(
                    "a verifying lift was added after your close, so the hold is checked before "
                    "anything else happens."
                )
        steps = out

        if self._round_budget:
            left = max(0, int(self._round_budget) - int(self._round_used))
            cost = [st for st in steps if str(st.get("op")) not in ("policy", "locate")]
            if left and len(cost) > left:
                trimmed, spent = [], 0
                for st in steps:
                    if str(st.get("op")) != "policy":
                        if spent >= left:
                            continue
                        spent += 1
                    trimmed.append(st)
                notes.append(
                    f"only {left} action(s) were left in this round, so the plan was cut to fit."
                )
                steps = trimmed or [{"op": "policy", "chunks": 1}]
        return steps, notes

    def _plan_gate(self, plan: Sequence[Any]) -> tuple[int, str] | None:
        """Validate controller faults and explicitly enabled strategy rules."""
        steps = [st if isinstance(st, dict) else {} for st in plan]
        ops = [str(st.get("op")) for st in steps]

        # R5 (no verbatim replay): after a rewind, a plan identical to one that already ran in a
        # failed attempt of this window reproduces the same failure (rtj12b: "reopen + hand back"
        # six times in a row). Positions compare at 5 mm, angles at 0.05 rad.
        sig = self._plan_sig(steps)
        if rules_for(self).reject_repeated_plans and any(op != "policy" for op in ops):
            for att, old in self._failed_plan_sigs:
                if old == sig:
                    return 0, (
                        f"this plan is the same as one you already ran in attempt {att} of this "
                        "intervention, and that attempt failed and was rewound. Running it again "
                        "gives the same result. Change at least one real thing: the target position "
                        "(by 5 mm or more), the approach direction or height, the arm, the gripper "
                        "state, or grasp yourself instead of handing back."
                    )

        # R4
        if self._cartesian_blocked or self._window_faults > 0:
            for i, op in enumerate(ops):
                if op not in ("gripper", "policy"):
                    return i, (
                        "a step in this intervention already missed, overshot or was clipped; "
                        "from that arm configuration further Cartesian moves (move_to, nudge, "
                        "lift, rotate, retreat, move_both, lift_both) fail the same way and are "
                        "refused for the rest "
                        "of this intervention. Open the fingers if they are shut on nothing, "
                        "hand back one chunk, or end the intervention as fixed."
                    )
        if rules_for(self).require_repair_before_policy:
            for i, op in enumerate(ops):
                if op == "policy" and (i == 0 or ops[i - 1] == "policy"):
                    return i, "The configured strategy requires a repair before each policy step."
        # Bimanual commands can close a gripper too.
        for i, st in enumerate(steps):
            if ops[i] == "gripper":
                state = str(st.get("state") or st.get("action") or "")
                if state not in ("close", "grasp", "shut"):
                    continue
            elif ops[i] in self._BIMANUAL_OPS:
                if not any(
                    self._is_close_value(st.get(k))
                    for k in ("gripper", "gripper_left", "gripper_right")
                ):
                    continue
            else:
                continue
            if (
                rules_for(self).require_policy_before_close
                and self._round_policy_chunks <= 0
                and "policy" not in ops[:i]
            ):
                return i, "The configured strategy requires a policy attempt before a manual close."
            if (
                rules_for(self).require_lift_after_close
                and ops[i] != "lift_both"
                and not ({"lift", "lift_both"} & set(ops[i + 1 :]))
            ):
                return i, (
                    "a manual close must be followed by a lift in the same plan so the grasp is "
                    'verified before anything else happens; add {"op": "lift", "dz": 0.04, '
                    '"gripper": "hold"} after it.'
                )
        return None

    @staticmethod
    def _plan_sig(steps: Sequence[Mapping[str, Any]]) -> tuple:
        """Comparable form of a plan: op, arm, and every numeric argument rounded
        (metres to 5 mm, radians to 0.05, pixels to 4 px)."""

        def quantize(value: Any, resolution: float) -> Any:
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                return round(round(float(value) / resolution) * resolution, 4)
            if isinstance(value, (list, tuple)):
                return tuple(quantize(item, resolution) for item in value)
            if isinstance(value, Mapping):
                return tuple(
                    sorted(
                        (key, quantize(item, 4.0 if key == "pixel" else resolution))
                        for key, item in value.items()
                    )
                )
            return value

        signature = []
        for step in steps:
            items = []
            for key, value in sorted(step.items()):
                resolution = 0.05 if key == "drot" else 0.005
                if key in (
                    "op",
                    "arm",
                    "state",
                    "gripper",
                    "action",
                    "gripper_left",
                    "gripper_right",
                    "to",
                ):
                    normalized = str(value).lower()
                else:
                    normalized = quantize(value, resolution)
                items.append((key, normalized))
            signature.append(tuple(items))
        return tuple(signature)

    @staticmethod
    def _is_close_value(value: Any) -> bool:
        if isinstance(value, str):
            return value.lower() in ("close", "grasp", "shut")
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            return float(value) > 0.0  # OSC convention: +1 = close
        return False
