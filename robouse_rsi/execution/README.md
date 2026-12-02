# Execution：策略与代码执行

Execution 将工具请求、控制程序或策略输出转换为机器人动作。执行器按工具权限和动作预算运行。可从回执查看实际执行情况和异常，从评估器或环境结果查看任务是否完成。

| 目录 | 职责 |
| --- | --- |
| `actions/` | 候选动作执行、能力调用和实际步数记账 |
| `policies/` | VLA/WAM 绑定、有限预算 rollout、失败反馈 |
| `policies/action_dialogue.py` | 模型生成动作块、执行回执和下一轮决策的公共运行机制 |
| `policies/model_session.py` | 模型策略的会话状态和生命周期 |
| `policies/icl/` | 将动作对话接入 ICL rollout；示范和 anchor 规则在 `methods/robo_icl` |
| `code/shell/` | 持久 shell 会话与机器人命令执行 |
| `code/kernel/` | 隔离持久 Python worker、RPC、超时、停止和资源清理 |
| `code/session.py` | 通用持久代码会话、程序产物、知识访问与执行预算 |
| `code/dialogue/` | 代码对话执行接口、程序执行与 sandbox |
| `code/native/` | 原生仿真与独立代码策略进程的桥接 |
| `code/cells/` | 机器人 cells 的装配、证据捕获与宿主 |
| `code/primitives/` | 代码可见的机器人 API 和参数/结果契约 |
| `code/presentation/` | 根据实际代码 API 生成模型可见说明和任务输入 |
| [recovery/](recovery/) | 执行修复计划，扣减动作预算，将控制权交回策略 |
| `skills/` | 有界策略 Skill 调用与反馈 |
| `tools/` | 工具注册、参数校验和注入处理函数 |

[EpisodeRunner](../runtime/runners/episode.py) 协调动作提议、评估和恢复；[ActionChunkRunner](../runtime/runners/action_chunks.py) 管理动作块的决策轮数。单环境和批量环境的策略调用及逐步执行见 [PolicyRollout](policies/rollout.py)。

理解持久代码执行可以从 `code/session.py` 或 `code/kernel/host.py` 开始。PyRUA-Lean 和 HexaShell 共用会话管理，各自定义模型可见的接口。调整 PyRUA-Lean 的选择性反馈或 HexaShell 的机器人 API 时，从相应的方法页进入。

模型和 benchmark 的原生连接在 Integrations，公共感知/运动算法在 Robotics。代码的局部重试属于正在执行的程序；模型何时生成下一段代码由 Orchestration 或具体 Method 决定。服务、记录和进程启动设施复用 Runtime。

[整体架构](../README.md) · [机器人能力](../robotics/README.md) · [工具契约](tools/README.md) · [方法装配](../methods/README.md)
