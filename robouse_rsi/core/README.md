# Core data types and interfaces

Core defines data and protocols exchanged among multiple subsystems, relying only on the Python standard library and this package. Extensions for specialized interfaces such as workflows, knowledge bases, or model adapters are maintained by their respective subsystems.

| Entrypoint | Responsibilities |
| --- | --- |
| [types.py](types.py) · [decisions.py](decisions.py) | observations, action blocks, execution receipts, task results, and the Agent's decisions and tool calls |
| [ports.py](ports.py) · [workflows.py](workflows.py) | Action strategy and environment interface, as well as execution protocol between workflows and Runner |
| [model_input.py](model_input.py) · [services.py](services.py) | Model Input, Service Definition, Call Context, and Adapter Registration |
| [motion.py](motion.py) · [execution.py](execution.py) | Robot Motion Space, Motion Planning, Execution State, and Wait Messages |
| [robot_results.py](robot_results.py) · [segmentation.py](segmentation.py) | Control and perception results. Python cell and host process exchange data via result types. |
| [errors.py](errors.py) · [robot_errors.py](robot_errors.py) | Primitive execution failed due to robot command rejection |
| [recording/](recording/) | Experiment events, call context, and interaction records encoding |

Custom workflows using [Campaign and Exploration Protocol](../orchestration/campaign/contracts.py), model adapter using [PolicyModel / BasePolicy](../integrations/models/policy.py), and knowledge base using [KnowledgeProvider](../context/knowledge/providers.py).

## Decisions and actions

```text
Agent.decide(DecisionInput) → Decision → ToolCall
                                         ↓
                                execute primitive / call policy
                                         ↓
ActionPolicy.predict_actions(context) → ActionChunk → ExecutionReceipt
```

Decision description indicates the intent; action blocks describe robot control inputs; feedback describes the actual execution. `ToolOutcome` is the overall result of a tool call, which may include multiple control steps or zero-step perception operations; it is not equivalent to the underlying action feedback.

Standard actions use `EpisodeRunner(policy=...)`, while tool decisions use `AgentRunner(agent=...)`; executors accept `workflow`, with execution order determined by `EpisodeWorkflow` and `AgentWorkflow`. `Interaction` refers to the execution of an interaction, and `MemoryUnit` is an internal storage unit of memory, connected via a conversion protocol; no need to move the storage definition into the core.

## Workflow interfaces and model context

The `Workflow` convention defines `context_kind` and `run(context)`. `context_kind` is used to check whether the running interface matches the registered method; the actual `context` is implemented by the corresponding subsystem's runner, for example, `AgentContext` provides `decide / execute / finish`.

These objects represent executable operations. The `ModelContext` in `context/assembly` and the `GenerationInput` used by the model represent input data; the `CallContext` for service calls represents the role, conversation, and request identity. The three cannot be interchanged.

Custom workflows can be reused with existing execution protocols. When adding a new specialized protocol, place it in the subsystem responsible for that capability. See [Workflow Extension Guide](../orchestration/README.md).

## Environment interfaces

- The `Environment` is a session-level interface, with methods: `reset`, `observe`, `execute`, `is_done`, `result`, `action_schema`, and `close`. The `BenchmarkSession` implements this interface, responsible for thread management and closure constraints.
- `EnvironmentCodec` is the native adapter contract: reset / observe / execute / episode_done / result / action_schema; each method explicitly receives the native environment.
- The runtime and existing environment services access the lifecycle through a codec; it is not assumed that all benchmarks have reset/get_obs. The setup_demo of RoboTwin, the return value cache of RoboCasa, and the counters of RoboDojo are handled by their respective codecs.
- `EpisodeRunner.run(**reset_options)` passes the scene initialization parameters to the codec. The runner does not take over the responsibility of closing the environment held by the caller.

## Observations and native simulator data

The `Observation` only carries the task, control steps, sensor images, robot state, and optionally `episode_step_limit`. The original benchmark dictionary is not public observation data and does not automatically enter context or memory.

When native model input is required, the trusted model adapter explicitly calls `BenchmarkSession.native_observation()`. This extension is not part of the public Environment protocol and is not registered as an environment service operation callable by models. It returns the native data corresponding to the most recent `observe` call; `reset` or `execute` invalidates this view, requiring a new `observe` call to retrieve the data. A new benchmark may optionally omit this extension.

Historical `observation/v1` records still restore public fields, but the entire `environment_state` is discarded and no longer restored to public observations. Internal budgets for old fields are not inferred during migration; new budgets are explicitly saved via the `episode_step_limit` parameter.

## Experiment records

Publish events or bind the current call via `core.recording`. The recorder and reader share the `pack_interaction` and `unpack_interaction` from [recording/format.py](recording/format.py), with file and directory writes managed by the Runtime. See [Experiment Recording Format](../runtime/RECORDING.md).
