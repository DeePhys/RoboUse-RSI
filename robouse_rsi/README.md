# RoboUse-RSI 代码架构

一个方法由工作流、运行器和组件共同实现。工作流决定何时决策、验证、恢复或结束。Runner 按执行协议分派调用，组件完成具体计算，通过服务与适配器连接模型、策略或机器人环境。

```text
Workflow ↔ Runner ↔ Components ↔ Services and Adapters
```

| 层 | 接口和职责 | 代码入口 |
| --- | --- | --- |
| Workflow | `run(context)` 决定操作顺序、分支和阶段切换 | [工作流与编排](orchestration/README.md) |
| Runner | 为工作流提供运行上下文，准备输入，约束调用预算，处理取消、执行回执和运行记录 | [AgentRunner](orchestration/agents/runner.py) · [执行系统](execution/README.md) |
| Components | 组装上下文、作出决策、执行动作、验证结果、提炼知识 | [方法与扩展接口](methods/README.md) |
| Services and Adapters | 管理服务连接及资源生命周期，将组件请求转换为模型、策略和环境的协议 | [共享运行设施](runtime/README.md) · [外部接入](integrations/README.md) |

**启动时**，装配层按 `settings.yaml` 的工作流与职责绑定装配 `components.yaml` 中的组件，加载所选 Runner 的 `runtime.yaml`，准备对应的执行环境。**运行时**，工作流根据组件返回的实际结果继续推进。模型和环境 I/O 由相应组件发起，实验记录、资源创建和清理由运行设施负责。[方法启动入口](runtime/launch/method.py) · [记录格式](runtime/RECORDING.md)

## 组件边界

| 研究者要改变什么 | 修改位置 | 边界 |
| --- | --- | --- |
| 决策循环、计划恢复、监督接管、探索和测试 | [Orchestration](orchestration/README.md) | 验证组件给出判断，工作流决定下一步 |
| 本轮可见的历史、示范和知识 | [Memory / Context](memory/README.md) | 历史选择和上下文组装保留原始记录 |
| 动作块、代码会话、Skill 或策略调用 | [Execution](execution/README.md) | 执行回执记录实际动作和错误，任务成功由基准评分 |
| 风险检测、目标验证和对照指标 | [Evaluation](evaluation/README.md) | 区分在线判断与离线实验统计 |
| 从经历中提炼、修订知识 | [Learning](learning/README.md) | Learning 生成内容，Memory 管理保存、发布和冻结 |

组件可由程序或模型实现，同一实例可以承担多个职责。例如，RoboICL 的 `policy` 同时绑定 `orchestration` 和 `execution`，一次模型调用即可产生控制动作，`history` 独立选择历史。通用 Agent、动作对话、代码会话与并行监督各有运行协议，组件的输入、返回值和资源所有权必须与所选协议相符。[RoboICL 配置](methods/robo_icl/settings.yaml) · [工作上下文](memory/context/README.md)

## 新能力放在哪里

方法专用算法与提示词放在 `methods/<name>/`，可复用算法归入对应子系统。机器人几何、感知和运动控制属于 `robotics/`。外部模型或基准的协议转换属于 `integrations/`。UI 从实验记录读取事件、附件和结果，支持独立回放。[方法开发](methods/README.md) · [机器人能力](robotics/README.md) · [轨迹查看器](ui/README.md) · [架构约束测试](../tests/test_architecture.py)
