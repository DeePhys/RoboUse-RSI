# Core：共享数据与接口契约

Core 定义 OpenRSI 模块之间交换的数据和执行接口，只依赖 Python 标准库及 core 自身。它不读取配置或文件，不启动服务，不调用模型或仿真器。

| 文件 | 职责 |
| --- | --- |
| `types.py` | 公共观测、机器人动作、执行回执、检测/干预事件、一次交互和 episode 结果 |
| `decisions.py` | 能力描述、agent 决策、工具调用及执行结果；执行上下文携带取消和记录回调 |
| `ports.py` | `ActionPolicy`、`Environment`、`EnvironmentCodec` 共享协议 |
| `model_input.py` | context 与模型服务共享的 `GenerationInput`：指令、图片附件、输出 schema |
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

普通动作循环由 `EpisodeRunner(policy=...)` 驱动，工具决策循环由 `AgentRunner(agent=...)` 驱动。`Interaction` 是运行交互，`MemoryUnit` 是 memory 的内部存储单元，由转换协议连接；无需把存储定义搬入 core。

## 环境边界

- `Environment` 是会话级接口：reset / observe / execute / is_done / result / action_schema / close。`BenchmarkSession` 实现它，负责线程与关闭约束。
- `EnvironmentCodec` 是原生适配契约：reset / observe / execute / episode_done / result / action_schema；各方法显式接收原生环境。
- runtime 和已有环境服务通过 codec 访问生命周期；不得假设所有 benchmark 都有 reset/get_obs。RoboTwin 的 setup_demo、RoboCasa 的返回值缓存、RoboDojo 的计数器由各自 codec 处理。
- runner 的 `run(**reset_options)` 把场景初始化参数透传给 codec。runner 不接管调用方持有的环境关闭职责。

## 观测与原生数据

`Observation` 只携带任务、控制步、传感器图像、机器人状态及可选的 `episode_step_limit`。原始 benchmark 字典不属于公共观测，不自动进入 context 或 memory。

需要原生模型输入时，受信任的模型适配路径显式调用 `BenchmarkSession.native_observation()`。该扩展不属于公共 Environment 协议，不注册为模型可调用的环境服务操作。它返回最近一次 observe 对应的原生数据；reset/execute 会使该视图失效，须重新 observe 后读取。新 benchmark 可不提供此扩展。

历史 `observation/v1` 记录仍能恢复公共字段，但其中旧的 `environment_state` 整体丢弃，不再恢复到公共观测。旧字段内部的预算也不推断迁移；新的预算通过明确的 `episode_step_limit` 保存。

## Python 接口迁移

- `EpisodeRunner(agent=...)` → `EpisodeRunner(policy=...)`；`ActionPolicy.decide()` → `predict_actions()`。
- `EpisodeRunner.from_services(agent_role=...)` → `policy_role=...`；默认角色名仍为 `planner`。
- `ServiceAgent` → `ServiceActionPolicy`。
- 重复的 `benchmark.protocol.Benchmark/BenchmarkCodec` 定义移除，使用 `core.ports.Environment/EnvironmentCodec`。
- `SessionInput`、`JudgeResponse` 在 `services/judge_contracts.py`；文件读取与会话续接只在该服务边界提供。
- `InterventionError` → `PrimitiveExecutionError`。
- `Observation.environment_state` 移除；原生数据使用显式接口，步数预算使用 `episode_step_limit`。
- 未使用的 `Camera`、`Gripper`、`JSONRecord`、`ScreenResult` 已删除。没有保留旧 Python 转发入口；CLI 用法保持不变。
