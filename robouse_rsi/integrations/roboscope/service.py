"""RoboUse-RSI service adapter for a shared RoboScope Policy replica."""

from __future__ import annotations

import uuid

from robouse_rsi.core.services import BaseAdapter
from robouse_rsi.integrations.configuration import settings
from robouse_rsi.integrations.roboscope.codec import decode_actions, encode_observation


class RoboScopePolicyModel:
    """One isolated episode on an externally owned inference server."""

    def __init__(self, socket_path, *, seed=0, task="robouse_rsi", timeout=900, client_id=None):
        from roboscope_kit import PolicyClient

        self.client = PolicyClient(socket_path, timeout_s=float(timeout), encoding="msgpack")
        self.seed, self.task = int(seed), str(task)
        if self.seed < 0:
            raise ValueError("Policy seed must be nonnegative")
        self.client_id = client_id or "robouse_rsi"
        self.episode_id = None
        self.observation = None
        self.step = 0

    def health(self):
        return self.client.health()

    def reset(self):
        from roboscope_kit import EpisodeContext

        self.end_episode()
        episode_id = f"{self.client_id}-{uuid.uuid4().hex}"
        self.client.reset(EpisodeContext(episode_id, self.task, metadata={"seed": self.seed}))
        self.episode_id = episode_id
        self.observation = None
        self.step = 0

    def update_obs(self, observation):
        if self.episode_id is None:
            self.reset()
        self.observation = observation

    def get_action(self):
        if self.observation is None:
            raise RuntimeError("update_obs must precede prediction")
        source_step = (self.observation.get("astra_meta") or {}).get("step", self.step)
        observation = encode_observation(self.observation, self.episode_id, int(source_step))
        actions = decode_actions(self.client.act(observation).actions)
        self.step += len(actions)
        return actions

    def predict_actions(self, observation):
        self.update_obs(observation)
        return self.get_action()

    def end_episode(self):
        if self.episode_id is not None:
            episode_id, self.episode_id = self.episode_id, None
            self.client.end_episode(episode_id)
        self.observation = None

    def close(self):
        try:
            self.end_episode()
        finally:
            self.client.close()


class RoboScopePolicyAdapter(BaseAdapter):
    operations = frozenset({"reset", "update_obs", "get_action", "predict_actions"})
    exclusive = True

    def __init__(self, spec):
        self.config = settings(
            spec, {"socket_path", "seed", "task", "timeout", "client_id"}, {"socket_path"}
        )
        self.model = None

    def start(self):
        self.model = RoboScopePolicyModel(**self.config)

    def ready(self):
        return self.model.health().get("state") == "ready"

    def call(self, operation, payload, options, context):
        if options:
            raise ValueError("Policy inference options belong in model settings or observation")
        if operation not in self.operations:
            raise ValueError(f"Unsupported RoboScope policy operation: {operation}")
        method = getattr(self.model, operation)
        if operation in {"reset", "get_action"}:
            if payload is not None and payload != {}:
                raise ValueError(f"{operation} does not accept a payload")
            return method()
        return method() if payload is None else method(payload)

    def close(self):
        if self.model is not None:
            try:
                self.model.close()
            finally:
                self.model = None
