"""Action-policy episode loop over the shared native adapter contract."""

from __future__ import annotations

import json
from dataclasses import asdict, replace
from threading import get_ident
from typing import Any

from robouse_rsi.context.assembly.strategies import ContextStrategy
from robouse_rsi.context.assembly.types import ContextRequest, Demonstration, ModelContext
from robouse_rsi.context.memory.episode import EpisodeInteractionMemory, InteractionMemory
from robouse_rsi.core.ports import ActionPolicy, EnvironmentCodec
from robouse_rsi.core.types import (
    ActionChunk,
    EpisodeResult,
    ExecutionReceipt,
    Interaction,
    InterventionEvent,
)
from robouse_rsi.evaluation.detection.pipeline import MonitorInput, MonitorPipeline
from robouse_rsi.execution.actions.environment import EnvironmentExecution
from robouse_rsi.orchestration.recovery.planning.pipeline import (
    InterventionPipeline,
    InterventionRequest,
)
from robouse_rsi.orchestration.workflows.episode import EpisodeWorkflow


class EpisodeRunner:
    """Native lifecycle is entirely delegated to the supplied codec; caller owns closure."""

    def __init__(
        self,
        *,
        environment: Any = None,
        codec: EnvironmentCodec | None = None,
        execution: EnvironmentExecution | None = None,
        policy: ActionPolicy[ModelContext],
        context: ContextStrategy,
        memory: EpisodeInteractionMemory | InteractionMemory,
        monitor: MonitorPipeline | None = None,
        intervention: InterventionPipeline | None = None,
        demonstrations: tuple[Demonstration, ...] = (),
        max_replans: int = 3,
        workflow=None,
        recorder=None,
    ) -> None:
        self.recorder = recorder
        if execution is None:
            if codec is None:
                raise ValueError("Supply an execution component or an environment with its codec")
            execution = EnvironmentExecution(environment, codec)
        elif environment is not None or codec is not None:
            raise ValueError("Choose either execution or environment/codec")
        self.execution = execution
        self.policy = policy
        self.context = context
        self.memory = memory
        self.monitor = monitor or MonitorPipeline()
        self.intervention = intervention or InterventionPipeline()
        self.demonstrations = demonstrations
        if type(max_replans) is not int or max_replans < 1:
            raise ValueError("max_replans must be positive")
        self.max_replans = max_replans
        self.workflow = workflow if workflow is not None else EpisodeWorkflow()
        if self.workflow.context_kind != "episode":
            raise ValueError("EpisodeRunner requires an episode workflow")
        self._owner, self._running = get_ident(), False
        self._pending = None
        self._replans = 0

    @property
    def environment(self):
        return self.execution.environment

    @property
    def codec(self):
        return self.execution.codec

    def _call(self, category, operation, function, payload=None):
        if self.recorder is None:
            return function()
        return self.recorder.call(category, operation, function, payload)

    @classmethod
    def from_services(
        cls,
        *,
        services,
        context,
        memory,
        policy_role="planner",
        environment_role="environment",
        encode=None,
        decode=None,
        **kwargs,
    ):
        """Caller owns services; model-to-action conversion remains explicit."""
        from robouse_rsi.runtime.services.roles import (
            ServiceActionPolicy,
            ServiceEnvironment,
            ServiceEnvironmentCodec,
            identity,
        )

        kwargs.setdefault("recorder", getattr(services, "recorder", None))
        return cls(
            environment=ServiceEnvironment(services.role(environment_role)),
            codec=ServiceEnvironmentCodec(),
            policy=ServiceActionPolicy(
                services.role(policy_role), encode or identity, decode or identity
            ),
            context=context,
            memory=memory,
            **kwargs,
        )

    def _intervene(self, request):
        decision = self._call(
            "runtime", "intervention.decide", lambda: self.intervention.handle(request), request
        )
        event = decision.event or InterventionEvent(
            "pipeline",
            decision.status,
            {
                "reason": request.trigger.reason,
                "recommendation": request.trigger.recommended_action,
            },
        )
        self.memory.append(
            Interaction(
                request.observation,
                ActionChunk((), source="intervention", execution_note=json.dumps(asdict(event))),
                ExecutionReceipt(0, 0, "completed", final_step=request.observation.step),
                request.observation,
                monitor_events=(request.trigger,),
                intervention_events=(event,),
                provenance="intervention",
            )
        )
        return decision

    def _check_active(self):
        if not self._running or get_ident() != self._owner:
            raise RuntimeError("Episode execution requires its active owning thread")

    def ended(self):
        self._check_active()
        return self.execution.done()

    def finish(self, status=None):
        self._check_active()
        result = self.execution.result()
        return replace(result, status="intervention_" + status) if status else result

    def propose(self):
        self._check_active()
        if self._pending is not None:
            raise RuntimeError("Record pending execution before another proposal")
        if self._replans >= self.max_replans:
            raise RuntimeError("Replan budget exhausted")
        decision_history = getattr(self.memory, "decision_history", None)
        if decision_history is not None:
            interactions, trajectory = decision_history(self._observation)
        else:
            interactions = self.memory.context()
            trajectory = self.memory.context_items(self._observation)
        model_context = self.context.build(
            ContextRequest(
                observation=self._observation,
                interactions=interactions,
                trajectory=trajectory,
                demonstrations=self.demonstrations,
                action_schema=self.execution.action_schema(),
            )
        )
        return self._call(
            "runtime",
            "policy.propose",
            lambda: self.policy.predict_actions(model_context),
            model_context,
        )

    def check(self, phase, proposed, interaction=None):
        self._check_active()
        request = MonitorInput(
            phase=phase,
            observation=self._observation,
            proposed_action=proposed,
            interaction=interaction,
            history=self.memory.records(),
        )
        return self._call(
            "runtime", "detection.evaluate", lambda: self.monitor.evaluate(request), request
        )

    def actionable(self, results):
        return self.monitor.actionable(results)

    def intervene(self, trigger, proposed):
        self._check_active()
        return self._intervene(
            InterventionRequest(
                trigger=trigger,
                observation=self._observation,
                failed_action=proposed,
                history=self.memory.records(),
                capabilities=self.execution.action_schema(),
            )
        )

    def request_replan(self):
        self._check_active()
        self._replans += 1
        return self._replans < self.max_replans

    def execute(self, proposed, *, monitor_events=(), provenance="agent"):
        self._check_active()
        if self._pending is not None:
            raise RuntimeError("Record pending execution before another action")
        if self.ended():
            raise RuntimeError("Cannot execute after episode termination")
        before = self._observation
        receipt = self._call(
            "benchmark", "execute", lambda: self.execution.execute(proposed), proposed
        )
        self._observation = self._call("benchmark", "observe", self.execution.observe)
        self._replans = 0
        self._pending = Interaction(
            observation=before,
            proposed_action=proposed,
            receipt=receipt,
            result_observation=self._observation,
            monitor_events=monitor_events,
            provenance=provenance,
        )
        return self._pending

    def record(self, interaction, post_results=()):
        self._check_active()
        if interaction is not self._pending or interaction is None:
            raise ValueError("Only the pending interaction can be recorded once")
        self.memory.append(
            replace(
                interaction,
                monitor_events=interaction.monitor_events + post_results,
            )
        )
        if self.recorder is not None:
            self.recorder.event(
                "runtime",
                "memory.appended",
                data={
                    "interaction": replace(
                        interaction, monitor_events=interaction.monitor_events + post_results
                    )
                },
            )
        self._pending = None

    def run(self, **reset_options) -> EpisodeResult:
        if self._running or get_ident() != self._owner:
            raise RuntimeError("EpisodeRunner requires its idle owning thread")
        self._running = True
        self._replans = 0
        result, reason = None, "error"
        try:
            self._call(
                "benchmark",
                "reset",
                lambda: self.execution.reset(**reset_options),
                reset_options,
            )
            self._observation = self._call("benchmark", "observe", self.execution.observe)
            self.memory.reset(maximum=self._observation.episode_step_limit)
            result = self.workflow.run(self)
            if self._pending is not None:
                raise RuntimeError("Workflow returned without recording execution")
            if not isinstance(result, EpisodeResult):
                raise TypeError("Episode workflow must return EpisodeResult")
            reason = result.status
            return result
        except KeyboardInterrupt:
            reason = "interrupted"
            raise
        finally:
            try:
                # Preserve executed evidence if review or a custom workflow fails.
                if self._pending is not None:
                    self.record(self._pending)
            finally:
                self._running = False
                if self.recorder is not None:
                    self.recorder.finish(
                        reason, verdict=result, source="benchmark.result" if result else None
                    )
