"""Episode loop over the official RoboDojo and RoboTwin environment lifecycle."""

from __future__ import annotations

from typing import Any, Mapping, Protocol

from openrsi.context.strategies import ContextStrategy
from openrsi.context.types import ContextRequest, Demonstration, ModelContext
from openrsi.failure_detection.pipeline import MonitorInput, MonitorPipeline
from openrsi.intervention.pipeline import InterventionPipeline, InterventionRequest
from openrsi.memory.interaction import EpisodeInteractionMemory
from openrsi.runtime.types import (
    ActionChunk,
    EpisodeResult,
    ExecutionReceipt,
    Interaction,
    Observation,
)


class Agent(Protocol):
    def decide(self, context: ModelContext) -> ActionChunk: ...


class OfficialEnvironmentCodec(Protocol):
    """Translate data only; the environment lifecycle remains upstream-owned."""

    def observation(self, raw_observation: Any) -> Observation: ...

    def execute(self, environment: Any, action: ActionChunk) -> ExecutionReceipt: ...

    def episode_done(self, environment: Any) -> bool: ...

    def result(self, environment: Any) -> EpisodeResult: ...

    def action_schema(self, environment: Any) -> Mapping[str, Any]: ...


class EpisodeRunner:
    """Call only official ``reset/get_obs/take_action`` environment methods."""

    def __init__(
        self,
        *,
        environment: Any,
        codec: OfficialEnvironmentCodec,
        agent: Agent,
        context: ContextStrategy,
        memory: EpisodeInteractionMemory,
        monitor: MonitorPipeline | None = None,
        intervention: InterventionPipeline | None = None,
        demonstrations: tuple[Demonstration, ...] = (),
    ) -> None:
        self.environment = environment
        self.codec = codec
        self.agent = agent
        self.context = context
        self.memory = memory
        self.monitor = monitor or MonitorPipeline()
        self.intervention = intervention or InterventionPipeline()
        self.demonstrations = demonstrations

    def run(self) -> EpisodeResult:
        self.environment.reset()
        observation = self.codec.observation(self.environment.get_obs())
        while True:
            model_context = self.context.build(
                ContextRequest(
                    observation=observation,
                    interactions=self.memory.context(),
                    demonstrations=self.demonstrations,
                    action_schema=self.codec.action_schema(self.environment),
                )
            )
            proposed = self.agent.decide(model_context)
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
                decision = self.intervention.handle(
                    InterventionRequest(
                        trigger=trigger,
                        observation=observation,
                        failed_action=proposed,
                        history=self.memory.records(),
                        capabilities=self.codec.action_schema(self.environment),
                    )
                )
                if decision.terminate:
                    return self.codec.result(self.environment)
                if decision.action is not None:
                    proposed = decision.action
                elif decision.replan:
                    continue

            receipt = self.codec.execute(self.environment, proposed)
            result_observation = self.codec.observation(self.environment.get_obs())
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
                decision = self.intervention.handle(
                    InterventionRequest(
                        trigger=trigger,
                        observation=result_observation,
                        failed_action=proposed,
                        history=self.memory.records(),
                        capabilities=self.codec.action_schema(self.environment),
                    )
                )
                if decision.terminate:
                    return self.codec.result(self.environment)
                if decision.action is not None:
                    self.codec.execute(self.environment, decision.action)
                    result_observation = self.codec.observation(self.environment.get_obs())
                    if self.codec.episode_done(self.environment):
                        return self.codec.result(self.environment)
            observation = result_observation
