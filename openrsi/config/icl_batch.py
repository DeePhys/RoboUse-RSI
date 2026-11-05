"""Defaults and validation for independent ICL trial batches."""

from dataclasses import dataclass


@dataclass(frozen=True)
class ICLBatchConfig:
    episodes: int = 1
    effort: str = "xhigh"
    memory_strategy: str = "full"
    horizon: int = 10
    task: str = "align_blocks"
    model: str = "gpt-6-astra"
    provider: str = "codex"
    seed: int = 0
    layout: int = 0
    gpu: int = 0
    shots: int = 0

    def validate(self):
        if self.episodes < 1 or not 1 <= self.horizon <= 64:
            raise ValueError("Episode count must be positive; action horizon must be 1..64")
        if self.effort not in {"low", "medium", "high", "xhigh"}:
            raise ValueError("Unsupported reasoning effort")
        if self.memory_strategy not in {"full", "anchored"}:
            raise ValueError("Memory strategy must be full or anchored")
        if self.provider != "codex":
            raise ValueError("This batch preset currently supports the Codex action adapter")
        if self.shots != 0:
            raise ValueError(
                "This batch preset is zero-shot; use the single ICL command for demonstrations"
            )
        if not self.task or min(self.seed, self.layout, self.gpu, self.shots) < 0:
            raise ValueError("Task is required; seed/layout/GPU/shots must be nonnegative")
