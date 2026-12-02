# Core：共享数据与接口契约

Core 定义多个子系统交换的数据和共同遵循的协议，仅依赖 Python 标准库和本包。工作流、知识库或模型适配器专用的扩展接口由各自的子系统维护。

| 入口 | 职责 |
| --- | --- |
| [types.py](types.py) · [decisions.py](decisions.py) | 观测、动作块、执行回执、任务结果，以及 Agent 的决策与工具调用 |
| [ports.py](ports.py) · [workflows.py](workflows.py) | 动作策略与环境接口，以及工作流和 Runner 之间的执行协议 |
| [model_input.py](model_input.py) · [services.py](services.py) | 模型输入、服务定义、调用上下文与适配器注册 |
| [motion.py](motion.py) · [execution.py](execution.py) | 机器人动作空间、运动计划、执行状态和等待消息 |
| [robot_results.py](robot_results.py) · [segmentation.py](segmentation.py) | 控制与感知结果。Python cell 和宿主进程通过结果类型交换数据 |
| [errors.py](errors.py) · [robot_errors.py](robot_errors.py) | 原语执行失败与机器人命令拒绝 |
| [recording/](recording/) | 实验事件、调用上下文和交互记录编解码 |

自定义跨回合工作流使用 [Campaign 与探索协议](../orchestration/campaign/contracts.py)，模型适配器使用 [PolicyModel / BasePolicy](../integrations/models/policy.py)，知识库使用 [KnowledgeProvider](../context/knowledge/providers.py)。

## 决策与动作

```text
Agent.decide(DecisionInput) → Decision → ToolCall
                                         ↓
                                原语执行 / policy 调用
                                         ↓
ActionPolicy.predict_actions(context) → ActionChunk → ExecutionReceipt
```

决策描述调用意图；动作块描述机器人控制输入；回执描述实际执行。`ToolOutcome` 是一次工具调用的整体结果，可以包含多个控制步或零步感知操作；它不等同于底层动作回执。

普通动作使用 `EpisodeRunner(policy=...)`，工具决策使用 `AgentRunner(agent=...)`；执行器接受 `workflow`，操作顺序分别由 `EpisodeWorkflow` 与 `AgentWorkflow` 决定。`Interaction` 是运行交互，`MemoryUnit` 是 memory 的内部存储单元，由转换协议连接；无需把存储定义搬入 core。

## 流程接口与模型上下文

`Workflow` 约定 `context_kind` 和 `run(context)`。`context_kind` 用于方法注册时检查运行接口是否匹配；实际的 `context` 由对应子系统的运行器实现，例如 `AgentContext` 提供 `decide / execute / finish`。

这些对象表达可执行操作。`context/assembly` 中的 `ModelContext`、模型请求使用的 `GenerationInput` 表达输入数据；服务调用的 `CallContext` 表达角色、会话和请求身份。三者不可互换。

自定义工作流可复用已有执行协议。新增专用协议时，将它放在负责该能力的子系统中。详见 [工作流扩展指南](../orchestration/README.md)。

## 环境边界

- `Environment` 是会话级接口：reset / observe / execute / is_done / result / action_schema / close。`BenchmarkSession` 实现它，负责线程与关闭约束。
- `EnvironmentCodec` 是原生适配契约：reset / observe / execute / episode_done / result / action_schema；各方法显式接收原生环境。
- runtime 和已有环境服务通过 codec 访问生命周期；不得假设所有 benchmark 都有 reset/get_obs。RoboTwin 的 setup_demo、RoboCasa 的返回值缓存、RoboDojo 的计数器由各自 codec 处理。
- `EpisodeRunner.run(**reset_options)` 把场景初始化参数透传给 codec。runner 不接管调用方持有的环境关闭职责。

## 观测与原生数据

`Observation` 只携带任务、控制步、传感器图像、机器人状态及可选的 `episode_step_limit`。原始 benchmark 字典不属于公共观测，不自动进入 context 或 memory。

需要原生模型输入时，受信任的模型适配路径显式调用 `BenchmarkSession.native_observation()`。该扩展不属于公共 Environment 协议，不注册为模型可调用的环境服务操作。它返回最近一次 observe 对应的原生数据；reset/execute 会使该视图失效，须重新 observe 后读取。新 benchmark 可不提供此扩展。

历史 `observation/v1` 记录仍能恢复公共字段，但其中旧的 `environment_state` 整体丢弃，不再恢复到公共观测。旧字段内部的预算也不推断迁移；新的预算通过明确的 `episode_step_limit` 保存。

## 实验记录

通过 `core.recording` 发布事件或绑定当前调用。记录写入器与读取器共用 [recording/format.py](recording/format.py) 的 `pack_interaction` 和 `unpack_interaction`，项目目录和文件写入由 Runtime 管理。见 [实验记录格式](../runtime/RECORDING.md)。
