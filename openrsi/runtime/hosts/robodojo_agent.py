"""Run a configured generic agent or exploration method in the simulator owner."""

import json
from copy import deepcopy
from dataclasses import asdict
from pathlib import Path

from openrsi.config.agent import validate_config
from openrsi.config.agent_paths import resolve_agent_paths
from openrsi.config.documents import load_mapping
from openrsi.config.exploration import validate_exploration
from openrsi.integrations.benchmarks.codecs.robodojo import RoboDojoCodec
from openrsi.integrations.benchmarks.control.dual_arm_bridge import DualArmPrimitiveBridge
from openrsi.runtime.agent_run import assemble, save_agent_artifacts
from openrsi.runtime.exploration import ExplorationRunner
from openrsi.runtime.services import ServiceRuntime, builtin_registry
from openrsi.runtime.services.objects import EnvironmentAdapter
from openrsi.utils.paths import PROJECT_ROOT
from openrsi.utils.serialization import plain


def run(environment, config_path, output, *, layout):
    config = resolve_agent_paths(load_mapping(config_path), PROJECT_ROOT)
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

    registry = builtin_registry()
    registry.register("attached_benchmark", lambda spec: AttachedEnvironment())
    with ServiceRuntime(definitions, bindings, registry) as services:
        if exploration:
            config = deepcopy(config)
            config.setdefault("reset", {"seed": [layout]})
            return ExplorationRunner(config, services, output).run()
        output = Path(output)
        output.mkdir(parents=True, exist_ok=False)
        env, runner = assemble(agent_config, services, output)
        env.reset()
        try:
            result = runner.run(
                trigger={
                    "action_contract": env.client.call(operation="action_schema"),
                    "experience": {"root": "memory/", "output": "output/", "mode": "evaluate"},
                }
            )
            verdict = env.client.call(operation="result")
            value = {"agent": asdict(result), "benchmark": asdict(verdict)}
            (output / "result.json").write_text(json.dumps(plain(value), indent=2))
            return value
        finally:
            save_agent_artifacts(runner, output)
