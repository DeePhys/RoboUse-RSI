"""Episode-scoped execution component. The caller owns the environment lifetime."""

from dataclasses import dataclass
from typing import Any

from robouse_rsi.core.ports import EnvironmentCodec
from robouse_rsi.core.types import ActionChunk


@dataclass
class EnvironmentExecution:
    environment: Any
    codec: EnvironmentCodec

    def reset(self, **options):
        return self.codec.reset(self.environment, **options)

    def observe(self):
        return self.codec.observe(self.environment)

    def execute(self, chunk: ActionChunk):
        return self.codec.execute(self.environment, chunk)

    def done(self):
        return self.codec.episode_done(self.environment)

    def result(self):
        return self.codec.result(self.environment)

    def action_schema(self):
        return self.codec.action_schema(self.environment)
