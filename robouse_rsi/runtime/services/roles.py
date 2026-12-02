"""Functional roles translate domain requests; adapters handle connectivity."""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from robouse_rsi.core.types import ActionChunk, MonitorResult
from robouse_rsi.runtime.services.core import RoleClient


def identity(value):
    return value


@dataclass
class ServiceActionPolicy:
    client: RoleClient
    encode: Callable[[Any], Any] = identity
    decode: Callable[[Any], ActionChunk] = identity

    def predict_actions(self, context):
        action = self.decode(self.client.call(self.encode(context)))
        if not isinstance(action, ActionChunk):
            raise TypeError("planner/VLA decoder must return ActionChunk")
        return action


@dataclass
class ServiceMonitor:
    client: RoleClient
    encode: Callable[[Any], Any] = identity
    decode: Callable[[Any], MonitorResult] = identity
    name: str = "service_monitor"

    def evaluate(self, request):
        result = self.decode(self.client.call(self.encode(request)))
        if not isinstance(result, MonitorResult):
            raise TypeError("monitor decoder must return MonitorResult")
        return result


class ServiceEnvironment:
    """Facade consumed by EpisodeRunner; all calls use its execution session."""

    def __init__(self, client):
        self.client = client

    def reset(self, **options):
        return self.client.call(options or None, operation="reset")

    def observe(self):
        return self.client.call(operation="observe")

    def execute(self, action):
        return self.client.call(action, operation="execute")

    def done(self):
        return self.client.call(operation="episode_done")

    def result(self):
        return self.client.call(operation="result")

    def action_schema(self):
        return self.client.call(operation="action_schema")

    def execution_trace(self):
        return self.client.call(operation="execution_trace")


class ServiceEnvironmentCodec:
    def reset(self, environment, **options):
        environment.reset(**options)

    def observe(self, environment):
        return environment.observe()

    def execute(self, environment, action):
        return environment.execute(action)

    def episode_done(self, environment):
        return environment.done()

    def result(self, environment):
        return environment.result()

    def action_schema(self, environment):
        return environment.action_schema()
