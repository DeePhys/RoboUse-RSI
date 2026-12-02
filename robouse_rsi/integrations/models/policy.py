"""RoboUse-RSI policy lifecycle, independent of transport and benchmark packages.

Like the common policy-server convention, reset starts an episode, update_obs
supplies its latest input and get_action returns an action chunk. Data formats
are declared by each adapter; a uniform lifecycle does not make them identical.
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
