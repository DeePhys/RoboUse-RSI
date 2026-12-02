"""One owned RPC transport for every RoboUse-RSI policy lifecycle."""

from __future__ import annotations

import threading
from types import SimpleNamespace

from robouse_rsi.integrations.models.policy import BasePolicy
from robouse_rsi.integrations.transport.http_rpc import HttpRpcClient, HttpRpcServer

METHODS = frozenset(
    {
        "reset",
        "update_obs",
        "get_action",
        "predict_actions",
        "update_obs_batch",
        "get_action_batch",
        "notify_action_rejection",
        "finalize",
    }
)


class PolicyClient:
    def __init__(self, url, *, timeout=900, **metadata):
        if not url.startswith(("http://", "https://")):
            raise ValueError("RoboUse-RSI policy endpoint must use HTTP(S)")
        self.transport = HttpRpcClient(url)
        self._client = SimpleNamespace(config=SimpleNamespace(request_timeout_s=timeout))

    def call(self, func_name=None, obs=None, **kwargs):
        if func_name not in METHODS:
            raise ValueError(f"Unsupported policy operation: {func_name}")
        if obs is not None:
            if kwargs:
                raise ValueError("Use either obs or named parameters")
            return self.transport.call(
                func_name, args=(obs,), timeout_s=self._client.config.request_timeout_s
            )
        return self.transport.call(
            func_name, kwargs=kwargs, timeout_s=self._client.config.request_timeout_s
        )

    def reset(self):
        return self.call("reset")

    def update_obs(self, observation):
        return self.call("update_obs", observation)

    def get_action(self):
        return self.call("get_action")

    def predict_actions(self, observation):
        """Update observation and predict under one server-side lock."""
        return self.call("predict_actions", observation)

    def health(self):
        return self.transport.call("healthz", timeout_s=2)

    def close(self):
        """HTTP requests own their connections; this client holds no open session."""


def dispatch_for(model):
    lock = threading.RLock()

    def predict_actions(observation):
        model.update_obs(observation)
        return model.get_action()

    def supported(name):
        if name == "predict_actions":
            return all(supported(part) for part in ("update_obs", "get_action"))
        handler = getattr(model, name, None)
        if name in {"get_action", "update_obs_batch", "get_action_batch"} and getattr(
            handler, "__func__", None
        ) is getattr(BasePolicy, name, None):
            return False
        return callable(handler)

    def dispatch(method, args, kwargs):
        with lock:
            if method == "healthz":
                return {
                    "ready": True,
                    "operations": sorted(name for name in METHODS if supported(name)),
                }
            if method not in METHODS:
                raise ValueError(f"Unsupported policy operation: {method}")
            if not supported(method):
                raise NotImplementedError(
                    f"{type(model).__name__} does not implement policy operation {method!r}"
                )
            if method == "predict_actions":
                return predict_actions(*args, **kwargs)
            return getattr(model, method)(*args, **kwargs)

    return dispatch


def serve(model, *, host="127.0.0.1", port=19000):
    server = None
    try:
        server = HttpRpcServer((host, port), dispatch_for(model))
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        if server is not None:
            server.server_close()
        model.close()
