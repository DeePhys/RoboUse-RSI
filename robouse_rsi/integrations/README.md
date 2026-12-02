# 外部系统接入

本层连接模型与仿真器，并转换它们的协议。方法配置指定服务与角色，组件按工作流发起调用，Runtime 管理连接和资源释放。

| 目录/文件 | 接口职责 |
| --- | --- |
| [benchmarks/](benchmarks/README.md) | RoboDojo、RoboCasa、RoboTwin、LIBERO 和 LIBERO-PRO 的环境创建、生命周期、观测、控制、评分、状态快照 |
| `benchmarks/references/robodojo/` | RoboDojo 专属示范文件读取、校验和转换 |
| [models/](models/README.md) | Pi0.5/OpenWAM 等原生模型加载、观测转换、策略 HTTP/RPC 适配和服务端 |
| `providers/` | Chat、Responses、Codex、Qwen 的请求、响应和服务会话适配 |
| `transport/` | HTTP RPC、JSON RPC、二进制推理协议、原语远程连接 |
| [roboscope/](roboscope/service.py) | 将 RoboScope 策略会话接入策略服务，并转换观测与动作 |
| [hexashell/](hexashell/task_pack.py) | 为外部 HexaShell 任务包创建导入路径适配副本，保留原始文件 |
| `models/segmentation.py` | 可选 SAM3 文本分割服务，提供 mask 中心点证据 |
| `benchmarks/control/dual_arm_*`、`position_ik.py` | RoboDojo 原生深度与双臂运动适配；不负责探索/发布流程 |
| `configuration.py` | 接口设置与 endpoint 校验 |
| `registry.py` | 内置适配器名称到实现的注册 |

新增原生 benchmark 时，在[基准目录](../config/benchmarks.py)里登记环境工厂、codec、原生依赖路径和可选工具。远程原语的 Python 入口是 `robouse_rsi.execution.tools.remote.connect_tools`，通信协议由 `transport/json_rpc.py` 实现。Python cell 的进程隔离由 [Execution kernel](../execution/code/kernel/isolation.py) 管理。

服务适配器遵循 `core.services.ServiceAdapter`。模型生命周期遵循 `integrations.models.policy.PolicyModel`；benchmark 使用自己的 session 和 codec 保留原生成功标准。实现均延迟加载，导入模块不会启动模型或仿真器。

新增接入不应在这里实现记忆选择、监控时机或任务循环。可以复用公共类型和格式校验；本层不导入 `runtime`、`methods` 或 CLI。

新增接入的基本步骤：实现对应契约，注册加载器或适配器名称，由 Runtime 装配服务与角色。仅注册名称不会补齐模型与机器人的动作转换。内置名称和配置示例见 [服务指南](../runtime/services/README.md)，完整层次见 [架构说明](../README.md)。

原生工具会话使用 `providers/native_session.py` 管理隔离进程，`native_worker.py` 连接 Codex SDK 与 MCP。`models/pi05_rlinf.py` 提供参考 Pi0.5 加载与显式 checkpoint 排列；`transport/local_adapter.py` 为 SAM3 等独立服务提供通用进程/RPC 边界；`benchmarks/robodojo/steppable.py` 适配 steppable benchmark 包。实际配置和限制见 [原生工具会话指南](../../docs/native-tool-setup.md)。

`providers/file_relay.py` 是共享目录模型接口，`transport/file_exchange.py` 提供原子消息写入；worker 由 Runtime 启动，可使用现有模型适配器。请求和回应按会话/调用顺序关联，真实 provider 证据回传到统一实验记录。
