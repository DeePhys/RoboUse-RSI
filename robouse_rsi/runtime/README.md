# Runtime：共享运行设施

Runtime 负责启动实验、提供工作流使用的运行上下文、连接环境并记录结果。Agent 决策、工作流和跨回合阶段设计见 [Orchestration](../orchestration/README.md)。

| 代码组 | 职责 |
| --- | --- |
| [services/](services/) | 服务装配、调用、会话与取消。文件中继在 [file_relay.py](services/file_relay.py) |
| [launch/](launch/) | 分配运行目录、启动实验、管理进程与端口。UI 的预设实验由 [experiments.py](launch/experiments.py) 启停 |
| [runners/](runners/) | 提供 Agent、动作回合、动作块和窗口监督四种工作流所需的运行上下文 |
| `hosts/` | 仿真主线程及 benchmark 生命周期的组合边界，将方法接到原生环境 |
| `validation/` | 启动前资产、相机、代码策略和监督配置检查 |
| [recording/](recording/) | 写入回合与交互，保存证据、附件和视频，整理已有记录 |
| `datasets/` | 从记录生成符合条件的训练数据和参考资产 |
| [artifacts.py](artifacts.py) | 为执行器和探索流程保存数组快照，支持按引用还原 |

`hosts` 是组合边界，因此可以引用方法和子系统。普通算法、记忆存储和工作流不能借此直接操作仿真。各宿主仍保留自己的原生初始化/评分语义，调用方必须使用对应环境的重置和评分协议。

`ServiceRuntime` 默认最多等待在途调用 30 秒，超时传递取消信号并报错；不会强杀任意 Python 线程。模型 API 和适配器也必须有自身超时。

日志默认保存在外部资产根目录的 `runs/`，训练数据按配置发布到独立数据集合。UI 读取同一份运行记录，展示模型、策略、环境与运行时交互。查看目录布局和保存条件请从下列指南进入。

[服务](services/README.md) · [实验记录](RECORDING.md) · [训练数据](DATASETS.md) · [命名](NAMING.md) · [整体架构](../README.md)
