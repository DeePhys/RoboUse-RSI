from __future__ import annotations

from typing import Any

from robouse_rsi.core.errors import PrimitiveExecutionError


class InterventionBudgetMixin:
    """Account for actions and guard judge turns within a benchmark's intervention window."""

    def _spend_action(self, name: str) -> None:
        if self._round_budget is None:
            return
        if self._round_used >= self._round_budget:
            raise PrimitiveExecutionError(
                f"round action budget exhausted ({self._round_used}/{self._round_budget}): "
                "this round is over. Stop calling actions and write your summary.",
                reason="budget",
            )
        self._round_used += 1

    def harness_close_action_budget(self, control_token: str | None = None) -> dict[str, Any]:
        if self._round_token and str(control_token or "") != self._round_token:
            raise PermissionError(
                "closing the action budget requires the harness control token issued "
                "when the window was opened; this is a harness-only operation."
            )
        used = self._round_used
        resets = self._resets_this_window
        self._round_token = None
        self._round_budget = 0
        self._allow_cosmos = True
        self._resets_this_window = 0
        self._window_snapshot = None
        self._cartesian_blocked = False
        return {
            "ok": True,
            "actions_used": int(used),
            "resets": int(resets),
            "resets_used_total": int(self._resets_used),
            "intervene_control_steps": int(self._intervene_steps),
            "ik_failures": int(self._ik_failures),
        }

    def harness_judge_lock(self, control_token: str | None = None) -> dict[str, Any]:
        self._judge_locked = True
        self._judge_token = str(control_token) if control_token else None
        return {"ok": True, "judge_locked": True, "token_required": self._judge_token is not None}

    def harness_judge_unlock(self, control_token: str | None = None) -> dict[str, Any]:
        if self._judge_token and str(control_token or "") != self._judge_token:
            raise PermissionError(
                "unlocking the judge turn requires the harness control token issued "
                "when it was locked; this is a harness-only operation."
            )
        self._judge_locked = False
        self._judge_token = None
        return {"ok": True, "judge_locked": False}
