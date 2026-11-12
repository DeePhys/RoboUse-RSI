"""Run a configured generic agent or exploration method in the simulator owner."""

from copy import deepcopy

from openrsi.config.agent import validate_config
from openrsi.config.agent_paths import resolve_agent_paths
from openrsi.config.documents import load_mapping
from openrsi.config.exploration import validate_exploration
from openrsi.integrations.benchmarks.codecs.robodojo import RoboDojoCodec
from openrsi.integrations.benchmarks.control.dual_arm_bridge import DualArmPrimitiveBridge
from openrsi.orchestration.assembly.agent import execute_agent
from openrsi.orchestration.campaign.exploration import ExplorationRunner
from openrsi.runtime.services import ServiceRuntime, builtin_registry
from openrsi.runtime.services.objects import EnvironmentAdapter
from openrsi.utils.paths import PROJECT_ROOT


def preview_adapter(spec):
    """Describe the host's public operations without a simulator or an owner."""
    if spec.settings:
        raise ValueError("attached_benchmark does not accept standalone environment settings")

    def unavailable(*args, **kwargs):
        raise RuntimeError("Preview only: launch through the RoboDojo simulator host")

    adapter = EnvironmentAdapter(None, None)
    adapter.handlers = {name: unavailable for name in adapter.handlers}
    adapter.handlers.update({name: unavailable for name in DualArmPrimitiveBridge.operations})
    adapter.operations = frozenset(adapter.handlers)
    return adapter


def run(environment, config_path, output, *, layout, experiment=None):
    config = resolve_agent_paths(load_mapping(config_path), PROJECT_ROOT)
    if experiment is not None:
        config["experiment"] = {**config.get("experiment", {}), **experiment}
    exploration = "run" in config
    if exploration:
        agent_config, definitions, bindings = validate_exploration(config)
    else:
        agent_config = config
        definitions, bindings = validate_config(config)
    role = agent_config.get("environment_role", "environment")
    service_name = bindings[role].service
    if definitions[service_name].adapter != "attached_benchmark":
        raise ValueError("RoboDojo host config must bind an attached_benchmark environment")
    if agent_config.get("code_session", {}).get("phase") == "playground":
        from openrsi.integrations.benchmarks.codecs.robodojo_playground import (
            RoboDojoPlaygroundCodec,
        )

        codec = RoboDojoPlaygroundCodec()
    else:
        codec = RoboDojoCodec()
    bridge = DualArmPrimitiveBridge(environment, codec)

    class AttachedEnvironment(EnvironmentAdapter):
        def __init__(self):
            super().__init__(environment, codec)
            self._first_reset = True
            self.handlers["reset"] = self.reset
            for operation in bridge.operations:
                self.handlers[operation] = lambda payload, op=operation: bridge.call(
                    op, payload or {}
                )
            self.operations = frozenset(self.handlers)
            self.read_operations |= frozenset({"view_env_state", "back_project"})

        def reset(self, payload):
            options = {"seed": [layout], **(payload or {})}
            if not self._first_reset or options != {"seed": [layout]}:
                codec.reset(environment, **options)
            else:
                codec.prepare_evaluation(environment)
            self._first_reset = False
            bridge.reset_records()
            if hasattr(codec, "capture_initial"):
                codec.capture_initial(environment)

    registry = builtin_registry()
    registry.register("attached_benchmark", lambda spec: AttachedEnvironment())
    with ServiceRuntime(definitions, bindings, registry) as services:
        if exploration:
            config = deepcopy(config)
            config.setdefault("reset", {"seed": [layout]})
            return ExplorationRunner(config, services, output).run()
        return execute_agent(agent_config, services, output)
