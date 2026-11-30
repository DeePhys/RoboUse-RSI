# Runtime：共享运行设施

Runtime 提供跨子系统共用的资源、环境宿主、记录与产物设施。业务执行由所属子系统负责：持久代码在 `execution/code`，Agent 与 Campaign 在 `orchestration`，评测在 `evaluation`。

| 代码组 | 职责 |
| --- | --- |
| `services/` | 服务启动/关闭、角色路由、会话独占、取消及对象装配 |
| `launch/` | 配置启动、解释器选择、端口和所属进程管理 |
| `hosts/` | 仿真主线程及 benchmark 生命周期的组合边界，将方法接到原生环境 |
| `validation/` | 启动前资产、相机、代码策略和监督配置检查 |
| `recording/` | 真实交互、附件、命名、finalize 及上下文证据 |
| `datasets/` | 从记录生成符合条件的训练数据和参考资产 |
| `artifacts.py`、`run_paths.py` | 产物写入及并发运行目录分配 |
| `media.py`、`evidence.py` | 记录所需的媒体和证据产物 |
| `file_relay.py` | 共享目录的模型 worker 调度 |
| `ui_experiments.py` | CLI 注入 UI 的实验启动、状态和取消接口 |

`hosts` 是组合边界，因此可以引用方法和子系统。普通算法、记忆存储和工作流不能借此直接操作仿真。各宿主仍保留自己的原生初始化/评分语义，调用方必须使用对应环境的重置和评分协议。

`ServiceRuntime` 默认最多等待在途调用 30 秒，超时传递取消信号并报错；不会强杀任意 Python 线程。模型 API 和适配器也必须有自身超时。

日志默认保存在外部资产根目录的 `runs/`，训练数据按配置发布到独立数据集合。UI 读取同一份运行记录，展示模型、策略、环境与运行时交互。查看目录布局和保存条件请从下列指南进入。

[服务](services/README.md) · [实验记录](RECORDING.md) · [训练数据](DATASETS.md) · [命名](NAMING.md) · [整体架构](../README.md)
