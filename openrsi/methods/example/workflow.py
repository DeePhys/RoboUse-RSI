"""Keep recent decision history while verifying actions against complete feedback."""

from collections.abc import Mapping
from dataclasses import replace
from typing import Any

from openrsi.core.decisions import Decision, DecisionInput
from openrsi.orchestration.workflows.verified_agent import VerifiedAgentWorkflow


class Workflow(VerifiedAgentWorkflow):
    """Use the shared verifier and executor; limit only the planner's history view."""

    def __init__(self, *, history_limit: int = 8) -> None:
        super().__init__()
        if type(history_limit) is not int or history_limit < 1:
            raise ValueError("history_limit must be a positive integer")
        self.history_limit = history_limit

    def prepare_decision(
        self, request: DecisionInput, options: Mapping[str, Any]
    ) -> DecisionInput | Decision:
        prepared = super().prepare_decision(request, options)
        if isinstance(prepared, Decision):
            return prepared
        # The verifier sees full feedback; saved memory and evidence are unchanged.
        return replace(prepared, history=prepared.history[-self.history_limit :])
