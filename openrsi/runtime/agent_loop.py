"""Bounded decision/tool loop. One owner executes, cancellation is cooperative."""

from copy import deepcopy
from dataclasses import dataclass
from threading import Event, get_ident
from typing import Any, Mapping

from openrsi.core.decisions import (
    Decision,
    DecisionInput,
    ToolExecutionContext,
    ToolOutcome,
    ToolResult,
)
from openrsi.memory.tool_memory import ToolMemory


@dataclass(frozen=True)
class AgentRunResult:
    status: str
    decisions: int
    tool_calls: int
    result: Mapping[str, Any] | None = None


class AgentRunner:
    def __init__(
        self,
        *,
        agent,
        tools,
        observe,
        episode_done=lambda: False,
        memory=None,
        max_decisions=100,
        max_tool_calls=100,
        cancel=None,
        call_options=None,
    ):
        for value in (max_decisions, max_tool_calls):
            if type(value) is not int or value < 1:
                raise ValueError("Agent run bounds must be positive")
        self.agent, self.tools, self.observe, self.episode_done = (
            agent,
            tools,
            observe,
            episode_done,
        )
        self.memory = memory if memory is not None else ToolMemory()
        self.max_decisions, self.max_tool_calls = max_decisions, max_tool_calls
        self.cancel = cancel if cancel is not None else Event()
        self.call_options = call_options or (lambda turn: {})
        self._owner = get_ident()
        self._seen = set()
        self._running = False

    def _check_owner(self):
        if get_ident() != self._owner or self._running:
            raise RuntimeError("AgentRunner requires its idle owning thread")

    def run(self, *, trigger=None):
        self._check_owner()
        self._running = True
        feedback, count, turn = (), 0, 0
        try:
            for turn in range(1, self.max_decisions + 1):
                if self.cancel.is_set():
                    return AgentRunResult("cancelled", turn - 1, count)
                if self.episode_done():
                    return AgentRunResult("environment_terminal", turn - 1, count)
                observation = self.observe()
                request = DecisionInput(
                    observation,
                    self.memory.context(observation),
                    self.tools.specifications(),
                    feedback,
                    deepcopy(trigger or {}),
                )
                decision = self.agent.decide(request, **self.call_options(turn))
                if self.cancel.is_set():
                    return AgentRunResult("cancelled", turn, count)
                if not isinstance(decision, Decision):
                    raise TypeError("Agent must return Decision")
                if decision.kind in ("result", "finish"):
                    if decision.calls or not isinstance(decision.result, Mapping):
                        raise ValueError("Result decision must contain only a result")
                    return AgentRunResult(decision.kind, turn, count, decision.result)
                if decision.kind != "call" or not decision.calls or decision.result is not None:
                    raise ValueError("Invalid call decision")
                if count + len(decision.calls) > self.max_tool_calls:
                    return AgentRunResult("tool_budget", turn, count)
                ids = [c.id for c in decision.calls]
                if len(set(ids)) != len(ids) or set(ids) & self._seen:
                    raise ValueError("Duplicate tool call; execution will not be replayed")
                # Validate the entire batch before any side effect.
                resolved = [self.tools.resolve(c) for c in decision.calls]
                self._seen.update(ids)
                completed = []
                for call, (spec, handler) in zip(decision.calls, resolved):
                    if self.cancel.is_set() or self.episode_done():
                        break
                    before = self.observe()
                    trace = []

                    def record(entry):
                        trace.append(
                            {
                                **deepcopy(dict(entry)),
                                "parent_call_id": call.id,
                                "id": f"{call.id}:{len(trace)}",
                            }
                        )

                    execution = ToolExecutionContext(call.id, before, self.cancel.is_set, record)
                    count += 1
                    try:
                        outcome = handler(deepcopy(dict(call.arguments)), execution)
                        if not isinstance(outcome, ToolOutcome):
                            raise TypeError("Tool must return ToolOutcome")
                    except Exception as exc:
                        after = self.observe()
                        outcome = ToolOutcome(
                            "error",
                            after.step - before.step,
                            {"error_type": type(exc).__name__, "error": str(exc)},
                            tuple(trace),
                        )
                    else:
                        after = self.observe()
                    violation = None
                    if (
                        type(outcome.executed_steps) is not int
                        or outcome.executed_steps != after.step - before.step
                        or outcome.executed_steps < 0
                    ):
                        violation = "Tool receipt disagrees with observed execution"
                    if spec.effect == "read" and after.step != before.step:
                        violation = "Read capability advanced the environment"
                    if outcome.status not in ("completed", "interrupted", "error", "cancelled"):
                        violation = "Invalid tool outcome status"
                    if violation:
                        outcome = ToolOutcome(
                            "error",
                            after.step - before.step,
                            {"contract_error": violation, "reported": outcome.data},
                        )
                    outcome = ToolOutcome(
                        outcome.status, outcome.executed_steps, outcome.data, tuple(trace)
                    )
                    result = ToolResult(call, outcome, before, after)
                    self.memory.append(result)
                    if violation:
                        raise ValueError(violation)
                    # Send summaries, not every child control step, to the next decision.
                    completed.append(
                        ToolResult(
                            call,
                            ToolOutcome(
                                outcome.status,
                                outcome.executed_steps,
                                {**outcome.data, "trace_ids": [e["id"] for e in trace]},
                            ),
                            before,
                            after,
                        )
                    )
                    if outcome.status in ("error", "interrupted", "cancelled"):
                        break
                feedback = tuple(completed)
            status = (
                "environment_terminal"
                if self.episode_done()
                else "cancelled"
                if self.cancel.is_set()
                else "decision_budget"
            )
            return AgentRunResult(status, turn, count)
        finally:
            self._running = False
