"""Same-layout practice with cumulative recording indices across native resets.

Only the Playground lifecycle stays open at the native action limit. The native
executor still rejects actions at that limit; reset must restore its own budget.
"""

from dataclasses import replace

from robouse_rsi.core.recording import record_evidence
from robouse_rsi.integrations.benchmarks.codecs.robodojo import RoboDojoCodec
from robouse_rsi.integrations.benchmarks.state.robodojo import RoboDojoStateMixin


class _InitialScene(RoboDojoStateMixin):
    def __init__(self, environment):
        self.environment = environment
        self.snapshot = self._capture_snapshot("playground.initial")

    def _require_env(self):
        return self.environment


class RoboDojoPlaygroundCodec(RoboDojoCodec):
    def __init__(self):
        self.offset = self.generation = 0
        self.initial = None

    def capture_initial(self, environment):
        if self.initial is None:
            self.initial = _InitialScene(environment)

    def observe(self, environment):
        value = super().observe(environment)
        return replace(
            value,
            step=self.offset + value.step,
            episode_step_limit=(
                self.offset + value.episode_step_limit
                if value.episode_step_limit is not None
                else None
            ),
            metadata={
                **value.metadata,
                "scene_segment": self.generation,
                "native_step": value.step,
            },
        )

    def reset(self, environment, **options):
        if self.initial is None:
            raise RuntimeError("Initial Playground scene has not been captured")
        if self.initial.snapshot.get("unsnapshottable"):
            raise NotImplementedError("Same-scene reset is unavailable for cloth/fluid objects")
        before = self.observe(environment).step
        # Re-loading a layout can introduce new settling trajectories and
        # unstable clutter. Restore the captured physical/evaluator state using
        # the existing benchmark snapshot implementation, without physics steps.
        self.initial._apply_snapshot(self.initial.snapshot)
        self.__dict__.pop("_native_observation", None)
        self.offset = before
        self.generation += 1
        record_evidence(
            "runtime",
            "scene.reset",
            scene_segment=self.generation,
            cumulative_control_step=before,
            native_step=0,
        )

    def execute(self, environment, chunk):
        result = super().execute(environment, chunk)
        return replace(result, final_step=self.observe(environment).step)

    def episode_done(self, environment):
        # Practice can reset a completed/limited attempt. Run-level code and wall
        # budgets are enforced by the owning persistent session and AgentRunner.
        return False

    def result(self, environment):
        return replace(super().result(environment), steps=self.observe(environment).step)

    def action_schema(self, environment):
        # The dataset segmenter treats resets as boundaries even when the
        # cumulative control indices and action dimensions remain consecutive.
        return {**super().action_schema(environment), "scene_segment": self.generation}
