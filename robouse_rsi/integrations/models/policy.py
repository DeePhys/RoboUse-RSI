"""Define the benchmark-independent policy lifecycle for episode reset, observation updates
and action queries.
"""

from __future__ import annotations

from typing import Any, Protocol, runtime_checkable


@runtime_checkable
class PolicyModel(Protocol):
    def reset(self) -> None: ...
    def update_obs(self, observation: Any) -> None: ...
    def get_action(self) -> Any: ...
    def close(self) -> None: ...


class BasePolicy:
    """Single-episode adapter base; batch support must be implemented explicitly."""

    def reset(self):
        self._observation = None

    def update_obs(self, observation):
        self._observation = observation

    def get_action(self):
        raise NotImplementedError(f"{type(self).__name__}.get_action must produce an action chunk")

    def update_obs_batch(self, observations):
        raise NotImplementedError("This policy does not support batched episodes")

    def get_action_batch(self, env_idx_list=None):
        raise NotImplementedError("This policy does not support batched episodes")

    def close(self):
        self.reset()
