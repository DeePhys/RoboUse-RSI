"""Native episode operations shared by RoboDojo's attached controllers."""

from dataclasses import replace

from robouse_rsi.execution.actions.environment import EnvironmentExecution
from robouse_rsi.integrations.benchmarks.codecs.robodojo import RoboDojoCodec


class RoboDojoExecution(EnvironmentExecution):
    def __init__(self, environment):
        super().__init__(environment, RoboDojoCodec())

    def prepare(self):
        self.codec.prepare_evaluation(self.environment)

    @property
    def step(self):
        return int(self.environment.take_action_cnt[0])

    @property
    def limit(self):
        return int(self.environment.step_lim)

    def layout_metadata(self):
        return {
            "eval_seed": int(self.environment.eval_seed),
            "layout": int(self.environment.env_seeds[0]),
        }

    def native_observation(self):
        return self.environment.get_obs()

    def motion_observation(self, decision_index):
        from robouse_rsi.integrations.benchmarks.robodojo.motion.adapter import _observation

        return _observation(self.environment, decision_index)

    def finish_policy(self):
        # An active scene starts with success=True. Ask RoboDojo for its final reward.
        if not self.done():
            self.environment.success[0] = False
            self.done()
        return self.result()

    def scored_result(self):
        verdict = self.result()
        if not hasattr(self.environment, "get_score"):
            return verdict
        score = self.environment.reward_manager.get_score()[0]
        return replace(
            verdict,
            metrics={
                "episode_reward": verdict.metrics["episode_score"],
                "episode_score": 1.0 if verdict.success else float(score) / 100.0,
            },
        )
