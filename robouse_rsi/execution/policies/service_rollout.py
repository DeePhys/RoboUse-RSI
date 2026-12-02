"""Run the owned ICL rollout through RoboUse-RSI service bindings.

The evaluator owns reset, IK, tracking guards and scoring. These proxies route
actual policy/environment operations using the RoboUse-RSI rollout.
"""

from __future__ import annotations

import json
import os
import time
from pathlib import Path

from robouse_rsi.runtime.services import AdapterRegistry, RoleBinding, ServiceRuntime, ServiceSpec
from robouse_rsi.runtime.services.objects import ObjectAdapter


class TracedAdapter(ObjectAdapter):
    def __init__(self, *args, trace, **kwargs):
        super().__init__(*args, **kwargs)
        self.trace = Path(trace)
        self.unified = bool(os.environ.get("ROBOUSE_RSI_RECORDING_ROOT"))

    def call(self, operation, payload, options, context):
        event = {
            "role": context.role,
            "operation": operation,
            "session": context.session,
            "request_id": context.request_id,
            "started": time.time(),
        }
        try:
            result = super().call(operation, payload, options, context)
            event["status"] = "completed"
            return result
        except BaseException as error:
            event.update(status="failed", error_type=type(error).__name__)
            raise
        finally:
            event["elapsed_s"] = time.time() - event["started"]
            if not self.unified:
                with self.trace.open("a") as stream:
                    stream.write(json.dumps(event) + "\n")


class EnvironmentProxy:
    def __init__(self, environment, client):
        object.__setattr__(self, "_environment", environment)
        object.__setattr__(self, "_service", client)

    def __getattr__(self, name):
        return getattr(self._environment, name)

    def __setattr__(self, name, value):
        setattr(self._environment, name, value)

    def get_obs(self):
        return self._service.call(operation="observe")

    def take_action(self, action):
        return self._service.call(action, operation="execute")

    def is_episode_end(self):
        return self._service.call(operation="episode_done")


class PolicyProxy:
    def __init__(self, model_client, role):
        self.model_client = model_client
        self.role = role

    def __getattr__(self, name):
        return getattr(self.model_client, name)

    def call(self, *, func_name, **kwargs):
        return self.role.call(kwargs, operation=func_name)


def run_episode(environment, model_client, rollout):
    trace = Path(environment.save_dir) / "service-calls.jsonl"
    trace.parent.mkdir(parents=True, exist_ok=True)
    registry = AdapterRegistry()
    registry.register(
        "official_environment",
        lambda spec: TracedAdapter(
            {
                "observe": lambda _: environment.get_obs(),
                "execute": lambda action: environment.take_action(action),
                "episode_done": lambda _: environment.is_episode_end(),
            },
            exclusive=True,
            read_operations={"observe", "episode_done"},
            thread_bound=True,
            trace=trace,
        ),
    )
    methods = ("reset", "update_obs", "get_action", "notify_action_rejection", "finalize")
    registry.register(
        "icl_rpc",
        lambda spec: TracedAdapter(
            {
                method: (
                    lambda payload, method=method: model_client.call(func_name=method, **payload)
                )
                for method in methods
            },
            exclusive=True,
            trace=trace,
        ),
    )
    with ServiceRuntime(
        {"sim": ServiceSpec("official_environment"), "policy": ServiceSpec("icl_rpc")},
        {
            "environment": RoleBinding("sim", ("observe", "execute", "episode_done")),
            "policy": RoleBinding("policy", methods),
        },
        registry,
    ) as services:
        recording = None
        if os.environ.get("ROBOUSE_RSI_RECORDING_ROOT"):
            from robouse_rsi.runtime.recording import ExperimentRecorder

            recording = ExperimentRecorder(os.environ["ROBOUSE_RSI_RECORDING_ROOT"], attach=True)
            services.recorder = recording.episode(
                os.environ.get("ROBOUSE_RSI_EPISODE_ID", "episode_000")
            )
        else:
            (trace.parent / "service-bindings.json").write_text(
                json.dumps(services.describe(), indent=2)
            )
        return rollout(
            EnvironmentProxy(environment, services.role("environment")),
            PolicyProxy(model_client, services.role("policy")),
        )
