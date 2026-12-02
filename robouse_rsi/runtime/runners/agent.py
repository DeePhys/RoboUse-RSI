"""Bounded decision/tool loop. One owner executes, cancellation is cooperative."""

from collections.abc import Callable, Mapping
from copy import deepcopy
from threading import Event, get_ident

from robouse_rsi.context.assembly.builder import MemoryContext
from robouse_rsi.context.interfaces import ContextBuilder, InteractionMemory
from robouse_rsi.core.decisions import (
    Decision,
    DecisionInput,
    ToolExecutionContext,
    ToolOutcome,
    ToolResult,
)
from robouse_rsi.core.types import Observation
from robouse_rsi.core.workflows import AgentRunResult, DecisionPreparation
from robouse_rsi.execution.interfaces import ToolAccess
from robouse_rsi.orchestration.interfaces import Agent, Workflow


class AgentRunner:
    """Execute an agent workflow on its owning thread and enforce decision and tool-call budgets."""

    def __init__(
        self,
        *,
        agent: Agent,
        tools: ToolAccess,
        observe: Callable[[], Observation],
        episode_done: Callable[[], bool] = lambda: False,
        memory: InteractionMemory | None = None,
        context_builder: ContextBuilder | None = None,
        max_decisions: int | None = 100,
        max_tool_calls: int | None = 100,
        cancel: Event | None = None,
        call_options=None,
        workflow: Workflow | None = None,
        recorder=None,
    ):
        for value in (max_decisions, max_tool_calls):
            if value is not None and (type(value) is not int or value < 1):
                raise ValueError("Agent run bounds must be positive")
        self.recorder = recorder
        self._decision_id = None
        self.agent = agent
        self.tools = tools
        self.observe = observe
        self.episode_done = episode_done
        if memory is None:
            from robouse_rsi.context.memory.tool_memory import ToolMemory

            memory = ToolMemory()
        self.memory = memory
        self.context_builder = (
            context_builder if context_builder is not None else MemoryContext(memory)
        )
        self.max_decisions, self.max_tool_calls = max_decisions, max_tool_calls
        self.cancel = cancel if cancel is not None else Event()
        self.call_options = call_options or (lambda turn: {})
        self._owner = get_ident()
        self._seen_call_ids = set()
        self._running = False
        if workflow is None:
            from robouse_rsi.orchestration.workflows.agent import AgentWorkflow

            workflow = AgentWorkflow()
        self.workflow = workflow
        if self.workflow.context_kind != "agent":
            raise ValueError("AgentRunner requires an agent workflow")

    def _check_owner(self):
        if get_ident() != self._owner or self._running:
            raise RuntimeError("AgentRunner requires its idle owning thread")

    def _check_active(self):
        if get_ident() != self._owner or not self._running:
            raise RuntimeError("Execution requires the active owning thread")

    def finish(self, status: str = "method_complete") -> AgentRunResult:
        """Return the termination reason and the decisions and tool calls charged so far."""
        self._check_active()
        return AgentRunResult(status, self._decision_count, self._tool_call_count)

    def run(self, *, trigger=None) -> AgentRunResult:
        """Run the workflow on its owning thread and finalize the agent session on exit."""
        self._check_owner()
        self._running = True
        self._feedback, self._tool_call_count, self._decision_count = (), 0, 0
        self._pending = None
        self._trigger = deepcopy(trigger or {})
        status = "error"
        try:
            result = self.workflow.run(self)
            if not isinstance(result, AgentRunResult):
                raise TypeError("Agent workflow must return AgentRunResult")
            if (result.decisions, result.tool_calls) != (
                self._decision_count,
                self._tool_call_count,
            ):
                raise ValueError("Workflow result disagrees with runtime accounting")
            status = result.status
            return result
        finally:
            try:
                finish_session = getattr(self.agent, "finish_session", None)
                if finish_session is not None:
                    finish_session(self._feedback, status=status)
            finally:
                self._pending = None
                self._running = False

    def decide(
        self, *, prepare: DecisionPreparation | None = None
    ) -> Decision | AgentRunResult:
        """Produce one pending decision, or return a terminal result when the run must stop."""
        self._check_active()
        if self._pending is not None:
            raise RuntimeError("Execute the pending decision before requesting another")
        if self.cancel.is_set():
            return self.finish("cancelled")
        if self.episode_done():
            return self.finish("environment_terminal")
        if (
            self.max_decisions is not None
            and self._decision_count >= self.max_decisions
        ):
            return self.finish("decision_budget")
        observation = self.observe()
        request = self.context_builder.build(
            observation=observation,
            capabilities=self.tools.specifications(),
            feedback=self._feedback,
            trigger=deepcopy(self._trigger),
        )
        if not isinstance(request, DecisionInput):
            raise TypeError("Context builder must return DecisionInput")
        enrich = getattr(self.agent, "prepare_request", None)
        if enrich is not None:
            request = enrich(request)
            if not isinstance(request, DecisionInput):
                raise TypeError("Agent preparation must return DecisionInput")
        self._decision_count += 1
        self._decision_id = f"decision_{self._decision_count:06d}"
        options = dict(self.call_options(self._decision_count))

        def decide():
            prepared = (
                prepare(request, dict(options)) if prepare is not None else request
            )
            # Verification may wait on a service; cancellation must prevent another call.
            if self.cancel.is_set() or self.episode_done():
                return Decision(
                    "finish", result={"message": "Execution stopped during preparation"}
                )
            if isinstance(prepared, Decision):
                return prepared
            if not isinstance(prepared, DecisionInput):
                raise TypeError(
                    "Decision preparation must return DecisionInput or Decision"
                )
            return self.agent.decide(prepared, **options)

        if self.recorder is None:
            decision = decide()
        else:
            self.recorder.event(
                "runtime",
                "memory.selected",
                operation_id=self._decision_id,
                data={"selection": request.history, "observation": observation},
            )
            decision = self.recorder.call(
                "runtime",
                "agent.decide",
                decide,
                request,
                operation_id=self._decision_id,
                role="planner",
            )
        if self.cancel.is_set():
            return self.finish("cancelled")
        if self.episode_done():
            return self.finish("environment_terminal")
        if not isinstance(decision, Decision):
            raise TypeError("Agent must return Decision")
        self._pending = decision
        return decision

    def execute(self, decision: Decision) -> AgentRunResult | None:
        """Consume the pending decision once. Validate all tool calls before executing the batch."""
        self._check_active()
        if self._pending is None or decision is not self._pending:
            raise ValueError("Execute only the current decision once")
        self._pending = None
        if self.cancel.is_set():
            return self.finish("cancelled")
        if self.episode_done():
            return self.finish("environment_terminal")
        if decision.kind in ("result", "finish"):
            if decision.calls or not isinstance(decision.result, Mapping):
                raise ValueError("Result decision must contain only a result")
            return AgentRunResult(
                decision.kind,
                self._decision_count,
                self._tool_call_count,
                decision.result,
            )
        if decision.kind != "call" or not decision.calls or decision.result is not None:
            raise ValueError("Invalid call decision")
        if (
            self.max_tool_calls is not None
            and self._tool_call_count + len(decision.calls) > self.max_tool_calls
        ):
            return AgentRunResult(
                "tool_budget", self._decision_count, self._tool_call_count
            )
        call_ids = [tool_call.id for tool_call in decision.calls]
        if len(set(call_ids)) != len(call_ids) or set(call_ids) & self._seen_call_ids:
            raise ValueError("Duplicate tool call; execution will not be replayed")
        # Validate the entire batch before any side effect.
        resolved_calls = [self.tools.resolve(tool_call) for tool_call in decision.calls]
        self._seen_call_ids.update(call_ids)
        completed = []
        for call, (spec, handler) in zip(decision.calls, resolved_calls):
            if self.cancel.is_set() or self.episode_done():
                break
            result = self._execute_call(call, spec, handler)
            completed.append(result)
            if result.outcome.status in ("error", "interrupted", "cancelled"):
                break
        self._feedback = tuple(completed)
        return None

    def _execute_call(self, call, spec, handler):
        """Execute once, validate the receipt and save full evidence before returning a summary."""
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
        self._tool_call_count += 1
        try:
            if self.recorder is None:
                outcome = handler(deepcopy(dict(call.arguments)), execution)
            else:
                with self.recorder.scope(self._decision_id):
                    outcome = self.recorder.call(
                        "runtime",
                        call.name,
                        lambda: handler(deepcopy(dict(call.arguments)), execution),
                        dict(call.arguments),
                        operation_id=call.id,
                    )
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
        contract_error = None
        if (
            type(outcome.executed_steps) is not int
            or outcome.executed_steps != after.step - before.step
            or outcome.executed_steps < 0
        ):
            contract_error = "Tool receipt disagrees with observed execution"
        if spec.effect == "read" and after.step != before.step:
            contract_error = "Read capability advanced the environment"
        if outcome.status not in ("completed", "interrupted", "error", "cancelled"):
            contract_error = "Invalid tool outcome status"
        if contract_error:
            outcome = ToolOutcome(
                "error",
                after.step - before.step,
                {"contract_error": contract_error, "reported": outcome.data},
            )
        outcome = ToolOutcome(
            outcome.status, outcome.executed_steps, outcome.data, tuple(trace)
        )
        result = ToolResult(call, outcome, before, after)
        self.memory.append(result)
        if self.recorder is not None:
            self.recorder.event(
                "runtime",
                "memory.appended",
                operation_id=call.id,
                parent_operation_id=self._decision_id,
                data={
                    "interaction": result,
                    "unit": self.memory.units()[-1],
                    "trace": trace,
                },
            )
        if contract_error:
            raise ValueError(contract_error)
        # Send summaries, not every child control step, to the next decision.
        return ToolResult(
            call,
            ToolOutcome(
                outcome.status,
                outcome.executed_steps,
                {
                    **outcome.data,
                    "trace_ids": [trace_entry["id"] for trace_entry in trace],
                },
            ),
            before,
            after,
        )
