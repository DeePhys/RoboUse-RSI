"""Run a frozen policy against the attached scene during supervised windows."""

from robouse_rsi.core.types import Action, ActionChunk
from robouse_rsi.execution.actions.robodojo import RoboDojoExecution
from robouse_rsi.execution.policies.failure import PolicyConnection


class SupervisedPolicy:
    def __init__(self, environment, policy):
        self.scene = RoboDojoExecution(environment)
        self.policy = PolicyConnection(environment, policy)

    def call(self, name, **kwargs):
        return self.policy.call(name, **kwargs)

    def done(self):
        return self.scene.done()

    def observe(self):
        return self.scene.native_observation()

    def execute(self, action):
        chunk = ActionChunk((Action("robot", "native_policy", action),))
        return self.scene.execute(chunk)

    def mark_failure(self, exc):
        self.scene.environment._policy_failure = {
            "method": "supervision",
            "exception_type": type(exc).__name__,
            "classification": "supervision_service_failure",
            "official_score": None,
        }
