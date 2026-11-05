# Core：共享数据与接口契约

Core 定义 OpenRSI 模块之间交换的数据和执行接口，只依赖 Python 标准库及 core 自身。它不读取配置或文件，不启动服务，不调用模型或仿真器。

| 文件 | 职责 |
| --- | --- |
| `recording.py` / `recording_format.py` / `conversation_fields.py` | 实验事件契约与交互文件的无损编解码，不执行文件读写 |
| `types.py` | 公共观测、机器人动作、执行回执、检测/干预事件、一次交互和 episode 结果 |
| `decisions.py` | 能力描述、agent 决策、工具调用及执行结果；执行上下文携带取消和记录回调 |
| `ports.py` | `ActionPolicy`、`Environment`、`EnvironmentCodec` 共享协议 |
| `model_input.py` | context 与模型服务共享的 `GenerationInput`：指令、图片附件、输出 schema |
| `policy.py` | 原生模型 `PolicyModel` 生命周期和 `BasePolicy` 基类 |
| `services.py` | 服务定义、角色绑定、调用上下文、适配器协议及注册表 |
| `workflows.py` | `Workflow`、Agent/Episode/Window 三类执行上下文与 `AgentRunResult` |
| `exploration.py` | `ExplorationContext` 与 `AttemptResult`，连接多次尝试、评分、提炼和发布 |
| `errors.py` | `PrimitiveExecutionError`：普通动作和干预均可遇到的原语执行异常 |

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

`Workflow` 约定 `context_kind` 和 `run(context)`。`context_kind` 用于方法注册时检查运行接口是否匹配；实际的 `context` 由 Runtime 实现，例如 `AgentContext` 提供 `decide / execute / finish`，`ExplorationContext` 提供 `attempt / reflect / publish / finish` 及取消检查。

这些对象表达可执行操作。`components/context` 中的 `ModelContext`、模型请求使用的 `GenerationInput` 表达输入数据；服务调用的 `CallContext` 表达角色、会话和请求身份。三者不可互换。

新增流程如果需要新的执行能力，应在这里声明契约，在 Runtime 实现，再由 Methods 调用；仅注册新方法名称不会扩展接口。详见 [流程设计](../methods/README.md)。

## 环境边界

- `Environment` 是会话级接口：reset / observe / execute / is_done / result / action_schema / close。`BenchmarkSession` 实现它，负责线程与关闭约束。
- `EnvironmentCodec` 是原生适配契约：reset / observe / execute / episode_done / result / action_schema；各方法显式接收原生环境。
- runtime 和已有环境服务通过 codec 访问生命周期；不得假设所有 benchmark 都有 reset/get_obs。RoboTwin 的 setup_demo、RoboCasa 的返回值缓存、RoboDojo 的计数器由各自 codec 处理。
- `EpisodeRunner.run(**reset_options)` 把场景初始化参数透传给 codec。runner 不接管调用方持有的环境关闭职责。

## 观测与原生数据

`Observation` 只携带任务、控制步、传感器图像、机器人状态及可选的 `episode_step_limit`。原始 benchmark 字典不属于公共观测，不自动进入 context 或 memory。

需要原生模型输入时，受信任的模型适配路径显式调用 `BenchmarkSession.native_observation()`。该扩展不属于公共 Environment 协议，不注册为模型可调用的环境服务操作。它返回最近一次 observe 对应的原生数据；reset/execute 会使该视图失效，须重新 observe 后读取。新 benchmark 可不提供此扩展。

历史 `observation/v1` 记录仍能恢复公共字段，但其中旧的 `environment_state` 整体丢弃，不再恢复到公共观测。旧字段内部的预算也不推断迁移；新的预算通过明确的 `episode_step_limit` 保存。

## Python 接口迁移

- `EpisodeRunner(agent=...)` → `EpisodeRunner(policy=...)`；`ActionPolicy.decide()` → `predict_actions()`。
- `EpisodeRunner.from_services(agent_role=...)` → `policy_role=...`；默认角色名仍为 `planner`。
- `ServiceAgent` → `ServiceActionPolicy`。
- 重复的 `benchmark.protocol.Benchmark/BenchmarkCodec` 定义移除，使用 `core.ports.Environment/EnvironmentCodec`。
- `SessionInput`、`JudgeResponse` 在 `integrations/providers/judge_contracts.py`；文件读取与会话续接只在该服务边界提供。
- `InterventionError` → `PrimitiveExecutionError`。
- `Observation.environment_state` 移除；原生数据使用显式接口，步数预算使用 `episode_step_limit`。
- 未使用的 `Camera`、`Gripper`、`JSONRecord`、`ScreenResult` 已删除。没有保留旧 Python 转发入口；CLI 用法保持不变。

## 实验事件契约

`recording.py` 定义四类交互共享的 `ExperimentEvent` 与上下文证据接口；只使用标准库，不负责文件保存。存储由 Runtime 实现，见 [实验记录格式](../runtime/RECORDING.md)。

`campaign.py` 定义外层 `CampaignContext`、内层 `TrialExecutor` 和 `TrialResult`：流程决定运行哪个场景，执行器负责资源和原生评分。它不包含模型、仿真或持久化实现。

`execution.py` 定义原生代码策略共享的执行状态键和等待消息；`workflows.DecisionPreparation` 定义同步决策准备回调。两者不包含方法专属的验证、学习或恢复规则。

`ActionSpec` 显式接收机器人通道，不再内置 RoboDojo 的 14 维布局。`KnowledgeProvider` 定义跨任务知识的绑定、冻结和验证接口；`CodeDialogueContext` 定义代码对话流程所需操作。
