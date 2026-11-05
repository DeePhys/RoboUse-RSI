"""Action-policy episode loop over the shared native adapter contract."""

from __future__ import annotations

import json
from dataclasses import asdict, replace
from typing import Any

from openrsi.context.strategies import ContextStrategy
from openrsi.context.types import ContextRequest, Demonstration, ModelContext
from openrsi.core.ports import ActionPolicy, EnvironmentCodec
from openrsi.core.types import (
    ActionChunk,
    EpisodeResult,
    ExecutionReceipt,
    Interaction,
    InterventionEvent,
)
from openrsi.detection.pipeline import MonitorInput, MonitorPipeline
from openrsi.intervention.pipeline import InterventionPipeline, InterventionRequest
from openrsi.memory.episode import EpisodeInteractionMemory, InteractionMemory


class EpisodeRunner:
    """Native lifecycle is entirely delegated to the supplied codec; caller owns closure."""

    def __init__(
        self,
        *,
        environment: Any,
        codec: EnvironmentCodec,
        policy: ActionPolicy[ModelContext],
        context: ContextStrategy,
        memory: EpisodeInteractionMemory | InteractionMemory,
        monitor: MonitorPipeline | None = None,
        intervention: InterventionPipeline | None = None,
        demonstrations: tuple[Demonstration, ...] = (),
        max_replans: int = 3,
    ) -> None:
        self.environment = environment
        self.codec = codec
        self.policy = policy
        self.context = context
        self.memory = memory
        self.monitor = monitor or MonitorPipeline()
        self.intervention = intervention or InterventionPipeline()
        self.demonstrations = demonstrations
        if type(max_replans) is not int or max_replans < 1:
            raise ValueError("max_replans must be positive")
        self.max_replans = max_replans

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
        from openrsi.services.roles import (
            ServiceActionPolicy,
            ServiceEnvironment,
            ServiceEnvironmentCodec,
            identity,
        )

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
        decision = self.intervention.handle(request)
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

    def _stopped(self, status):
        return replace(self.codec.result(self.environment), status="intervention_" + status)

    def run(self, **reset_options) -> EpisodeResult:
        self.codec.reset(self.environment, **reset_options)
        observation = self.codec.observe(self.environment)
        self.memory.reset(maximum=observation.episode_step_limit)
        replans = 0
        while not self.codec.episode_done(self.environment):
            model_context = self.context.build(
                ContextRequest(
                    observation=observation,
                    interactions=self.memory.context(),
                    trajectory=self.memory.context_items(observation),
                    demonstrations=self.demonstrations,
                    action_schema=self.codec.action_schema(self.environment),
                )
            )
            proposed = self.policy.predict_actions(model_context)
            pre_results = self.monitor.evaluate(
                MonitorInput(
                    phase="before_execution",
                    observation=observation,
                    proposed_action=proposed,
                    history=self.memory.records(),
                )
            )
            trigger = self.monitor.actionable(pre_results)
            if trigger is not None:
                decision = self._intervene(
                    InterventionRequest(
                        trigger=trigger,
                        observation=observation,
                        failed_action=proposed,
                        history=self.memory.records(),
                        capabilities=self.codec.action_schema(self.environment),
                    )
                )
                if decision.terminate:
                    return self._stopped(decision.status)
                if decision.action is not None:
                    proposed = decision.action
                elif decision.replan:
                    replans += 1
                    if replans >= self.max_replans:
                        return self._stopped("replan_budget")
                    continue

            replans = 0
            receipt = self.codec.execute(self.environment, proposed)
            result_observation = self.codec.observe(self.environment)
            interaction = Interaction(
                observation=observation,
                proposed_action=proposed,
                receipt=receipt,
                result_observation=result_observation,
                monitor_events=pre_results,
            )
            post_results = self.monitor.evaluate(
                MonitorInput(
                    phase="after_execution",
                    observation=result_observation,
                    proposed_action=proposed,
                    interaction=interaction,
                    history=self.memory.records(),
                )
            )
            self.memory.append(
                Interaction(
                    observation=interaction.observation,
                    proposed_action=interaction.proposed_action,
                    receipt=interaction.receipt,
                    result_observation=interaction.result_observation,
                    monitor_events=interaction.monitor_events + post_results,
                )
            )
            if self.codec.episode_done(self.environment):
                return self.codec.result(self.environment)
            trigger = self.monitor.actionable(post_results)
            if trigger is not None:
                decision = self._intervene(
                    InterventionRequest(
                        trigger=trigger,
                        observation=result_observation,
                        failed_action=proposed,
                        history=self.memory.records(),
                        capabilities=self.codec.action_schema(self.environment),
                    )
                )
                if decision.terminate:
                    return self._stopped(decision.status)
                if decision.action is not None:
                    recovery_start = result_observation
                    recovery_receipt = self.codec.execute(self.environment, decision.action)
                    result_observation = self.codec.observe(self.environment)
                    self.memory.append(
                        Interaction(
                            observation=recovery_start,
                            proposed_action=decision.action,
                            receipt=recovery_receipt,
                            result_observation=result_observation,
                            provenance="intervention",
                        )
                    )
                    if self.codec.episode_done(self.environment):
                        return self.codec.result(self.environment)
            observation = result_observation
        return self.codec.result(self.environment)
