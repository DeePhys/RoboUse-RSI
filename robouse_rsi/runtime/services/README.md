# Bind roles to services

Service defines "which model or environment to connect," and role defines "what it is used for." The same API can bind planning, detection, and intervention roles, and each role can be associated with a different model.

```text
Component input → RoleClient → ServiceRuntime → Integration → model / simulator
                    Role parameters, session, permissions     Protocol and connection
```

## Configure service bindings and workflows

Binding `screen → Qwen` and `judge → GPT` only determines who provides the capability. When screening occurs, whether to escalate after continuous alarms, and whether to validate after repair, are decided by [Methods](../../methods/README.md); Runtime executes these calls through the roles. Adding only one role does not automatically add it to the current workflow.

The `CallContext` carried by a service contains the call identity; the `run(context)` method of a workflow receives execution capability; and the model message context carries observations and history. These three contexts serve different purposes and are not automatically merged due to sharing a service.

## Module responsibilities

Relative to `robouse_rsi/`:

| Position | Responsibilities |
| --- | --- |
| [core/services.py](../../core/services.py) | Service specifications, role bindings, call context, and the adapter interface |
| [integrations/registry.py](../../integrations/registry.py) | Register adapter factories by name and build the default registry |
| [runtime/services/service_runtime.py](service_runtime.py) | Route calls through `RoleClient` and manage startup, concurrency, and shutdown with `ServiceRuntime` |
| `runtime/services/objects.py` | Bind local objects and existing environment to a service, constraining thread creation |
| `runtime/services/assembly.py` | `build_services(config)` builds services using the PipelineConfig. |
| `runtime/services/roles.py` | Action strategy, monitor, and environment role façade with data transformation |
| `runtime/services/chat_client.py` | Rotation of chat service instances and multiple deployed replicas |
| `config/runtime/services.py` | Parse service definitions and bind roles |
| `integrations/` | Model, benchmark, provider, and RPC adapter implementations |

## Configure and call a service

Save this configuration as `services.json` in the project root and set the endpoint and model to your deployed service. The same service handles two roles, with the sampling temperature set per role.

```json
{
  "benchmark": {"name": "robodojo"},
  "agent": {"policy_family": "icl"},
  "services": {
    "vision": {
      "adapter": "chat_http",
      "settings": {"endpoint": "http://127.0.0.1:8301", "model": "qwen38"}
    }
  },
  "bindings": {
    "planner": {"service": "vision", "operation": "generate", "profile": {"temperature": 0.2}},
    "monitor": {"service": "vision", "operation": "generate", "profile": {"temperature": 0.0}}
  }
}
```

- `settings` configures connection, model, and startup parameters; `profile` configures default invocation parameters for a role, with individual calls able to override them.
- Credentials are referenced via the `api_key_env` environment variable and do not automatically expand `${...}`.
- A service with the same name is created only once per Runtime, and each role defaults to having its own session. Roles do not automatically share or merge prompt histories.

The following example sends two requests to a deployed model:

```python
from robouse_rsi.config.pipeline import PipelineConfig
from robouse_rsi.runtime.services.assembly import build_services

config = PipelineConfig.load("services.json")
with build_services(config) as services:
    planner = services.role("planner")
    monitor = services.role("monitor")
    response = planner.call([{"role": "user", "content": "Plan the next step."}])
    diagnosis = monitor.call([{"role": "user", "content": "Check this observation."}])
```

Load configuration and construct Runtime without making model requests; the service starts up on the first call. The `describe()` method returns only the bound operations and does not return credentials. Responses still follow the adapter protocol and do not automatically interpret any text as robot actions.

## Built-in adapters

| adapter | Input → Output | Main Configuration |
| --- | --- | --- |
| `chat_http` | messages → Chat Completions Original Response | endpoint, model; optional api_key_env, timeout |
| `structured_chat` | GenerationInput → Structured validation result | endpoint, model; optional api_key_env, timeout, use_json_schema, enable_thinking |
| `structured_responses` | GenerationInput → Structured validation result | endpoint, model; optional api_key_env (default OPENAI_API_KEY), timeout, network_mode, use_json_schema; profile supports effort/max_output_tokens |
| `codex_actions` | Response Style Context → act Tool Response | model (optional binary); pass directory when calling; profile can set effort/timeout |
| `codex_structured` | GenerationInput → Structured validation result | model (optional binary); pass directory when calling; profile can set effort/timeout |
| `native_session` | Persistent SDK Session | Independent interpreter, backend, model, and session parameters, see native tool guide |
| `file_relay` | Shared directory requests and responses | worker uses an independent model service, with evidence passed through a session and associated with a request ID |
| `local_adapter` | Local Isolation Adapter Service | adapter, Python, and service configuration, such as SAM3 |
| `judge` | SessionInput → JudgeResponse | engine = `api` or `qwen`; pass output when calling; continue_session controls role session continuation |
| `policy_http` | InferenceRequest → InferenceResponse | endpoint; optional timeout/retries; uses binary `/v1/infer` protocol |
| `local_pi05` | Manage the local LeRobot Pi0.5 process using policy_http | weights, port, log; optional: python, device, timeout, startup_timeout |
| `policy_rpc` | Native model lifecycle and predict_actions | endpoint; optional timeout; attached to existing RoboUse-RSI policy service |
| `local_policy` | Manage the local model service process, similar to policy_rpc | model, port; optional benchmark, model_settings, python, log, timeout, startup_timeout |
| `benchmark` | reset/observe/execute/episode_done/result/action_schema | name; settings are constructor parameters, reset_options are scene initialization parameters |
| `http_rpc` | Operation parameters dict → RPC raw return value | endpoint, methods whitelist; optional read_operations, exclusive, timeout |

`GenerationInput` is in `core/services.py`; `SessionInput` and `JudgeResponse` are in `integrations/providers/judge_contracts.py`. The `judge` API engine supports the complete Responses endpoint, `api_key_env`, and `proxy`. The Qwen engine uses QWEN_HOST/QWEN_PORTS. Structured review can be accessed via `structured_chat` with Qwen, or through `structured_responses` with GPT Responses. Both methods preserve input image order, validation results, and history selected by the context module. The Qwen paper's thinking feature is disabled with `enable_thinking: false`. The Responses' `network_mode: system` uses system proxy configuration, while `direct` uses direct connection.

Adapter does not install dependencies, does not download weights, and does not infer robot action format. The model, checkpoint, benchmark, and execution environment must be compatible.

## Connect policies and environments

The `environment` is the native RoboDojo environment created by the caller; `encode_plan` converts a ModelContext to the requested model, and `decode_action` converts the response to an ActionChunk. The `config` uses the PipelineConfig defined above.

```python
from robouse_rsi.config.runtime.services import parse_services
from robouse_rsi.integrations.benchmarks.codecs.robodojo import RoboDojoCodec
from robouse_rsi.orchestration.registry import builtin_workflows
from robouse_rsi.orchestration.assembly.pipeline import build_context, build_memory
from robouse_rsi.runtime.runners.episode import EpisodeRunner
from robouse_rsi.runtime.services import RoleBinding, ServiceRuntime, ServiceSpec, builtin_registry
from robouse_rsi.runtime.services.objects import EnvironmentAdapter

registry = builtin_registry()
registry.register(
    "official_environment", lambda spec: EnvironmentAdapter(environment, RoboDojoCodec())
)
definitions, bindings = parse_services(config.services, config.bindings)
definitions["sim"] = ServiceSpec("official_environment")
bindings["environment"] = RoleBinding(
    "sim", ("reset", "observe", "execute", "episode_done", "result", "action_schema")
)
workflow = builtin_workflows().build({"name": "episode"}, context_kind="episode")
with ServiceRuntime(definitions, bindings, registry) as services:
    runner = EpisodeRunner.from_services(
        services=services,
        policy_role="planner",
        context=build_context(config),
        memory=build_memory(config),
        workflow=workflow,
        encode=encode_plan,
        decode=decode_action,
    )
    result = runner.run()
```

Switch to VLA by using `policy_role="vla"` and provide corresponding encode/decode functions. The `ServiceMonitor(client, encode, decode)` can be integrated with MonitorPipeline, where the decoded result must be of type MonitorResult. Detection and intervention can be performed using independent models, with the actual invocation timing determined by the workflow.

Primitive calls use `ModelAPI(service=tools_role)`, and direct connection to remote primitive services uses `execution.tools.remote.connect_tools(endpoint)`. Both methods are subject to the public capability whitelist and parameter validation.

## Runtime behavior

- Call serially within the same service instance, and parallelly across different instances. When planning and monitoring parallel execution, configure two service instances.
- Stateful strategies and environments are exclusive to a single session; read-only operations can be shared as declared. The `predict_actions` function completes its update_obs/get_action within a single server call.
- EnvironmentAdapter is used to create threads for executing simulation operations. The initialization of RoboDojo's SimulationApp is still managed by the simulation host and cannot be created or operated by any HTTP worker thread.
- When the runtime shuts down, it rejects new calls and waits for all previously accepted calls to complete; it recycles the process started by the runtime, and remote services attached to it are not automatically shut down. This does not provide global locks across runtimes or across processes.
- Configuration entry point differs: `agent --config` uses Agent configuration; RoboDojo native supervision uses `--reviewer-config`; Python episode uses PipelineConfig + `build_services`. The old `run --config` does not accept any services/bindings.

CLI preview using the included agent configuration; configure its model and benchmark before execution:

```bash
python -m robouse_rsi agent --config robouse_rsi/recipes/experiments/embodied_evo.agent.yaml --dry-run
```

After deploying the service, you can use a short episode to view the complete process from a model request to environment scoring. [Start Configuration](../../recipes/launch/README.md) · [RoboDojo Supervised Run](../../orchestration/supervision/NATIVE.md)

## Call records

After passing `recorder=episode_recorder` to `ServiceRuntime`, you can view the role, service, conversation, request parameters, and input/output attachments in decision events. Nested tool calls in the background screening thread will also be associated with the corresponding events. Credentials are excluded and only the native SDK's public inputs and events are saved. [Experiment Record Format](../RECORDING.md)

### Shutdown and cancellation

`ServiceRuntime.close(timeout=30)` limits the time spent waiting for pending calls, rejecting new calls during closure. A timeout triggers `CallContext.cancel` and raises a `TimeoutError`; after the call is stopped, the `close()` method must be called again, and resources remain held by the current Runtime. The adapter executes `close()` in the original call thread, preserving the thread requirements of the simulator. Third-party adapters must set timeouts for their network requests and resource cleanup; this interface does not forcibly terminate any Python threads.

If `local_policy` cannot find weights or a tokenizer, first verify the local path in the model configuration. Pre-checks are performed before creating logs, temporary configurations, and subprocesses. Only after the pre-checks pass can the policy service check GPU, model dependencies, and weight loading.

Native language, reference Pi0.5 and SAM3 full deployment examples see [Native Tools Guide](../../../docs/experiments/native-tool-setup.md). The client implementation for file transfer is `integrations/providers/file_relay.py`, and the worker scheduling is `runtime/services/file_relay.py`; both must access the same shared directory and cannot be configured solely by service names to establish remote network channels.
