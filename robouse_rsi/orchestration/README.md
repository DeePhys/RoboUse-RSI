# 工作流与 Agent 协作

工作流根据当前状态决定何时决策、调用工具、验证、重试或结束。Runner 提供可调用的操作并返回结果，组件实现算法，服务和适配器负责外部交互。编排可以由同一 Agent 连续决策，也可以在多个角色之间分配任务。

| 需求 | 入口 | 行为 |
| --- | --- | --- |
| 单 Agent 的决策与工具调用 | [Agent 工作流](workflows/agent.py) · [AgentRunner](../runtime/runners/agent.py) | 组装决策输入，处理 `call`、`result` 或 `finish`，记录回执和预算 |
| 验证计划并恢复 | [验证工作流](workflows/verified_agent.py) · [EMERGE-Policy](../methods/emerge_policy/README.md) | 验证器输出判断，工作流决定推进、重试或切换分支 |
| 直接动作或持久代码会话 | [动作块](workflows/action_chunks.py) · [代码会话](workflows/robot_cells.py) | 根据每段执行的反馈发起下一轮决策 |
| 策略监督与接管 | [窗口监督](workflows/window_supervision.py) · [监督协议](supervision/README.md) | 对策略窗口进行筛查、确认、干预和复核 |
| 多次探索、冻结和独立测试 | [探索](workflows/exploration.py) · [Campaign](workflows/campaign.py) | 安排同一场景的尝试与经验发布，再切换到新的测试会话 |

## 代码入口

- [workflows/](workflows/) 定义回合内的决策顺序和分支。[campaign/](campaign/) 管理跨回合探索与独立测试。
- [agents/](agents/) 实现 Agent 决策，[planning/](planning/) 保存计划与分支状态，[recovery/planning/](recovery/planning/) 定义干预决定和修复计划校验。实际修复动作在 [execution/recovery/](../execution/recovery/)。
- [assembly/](assembly/) 按配置绑定工作流、Agent、工具和上下文。[子 Agent 委托](assembly/delegation.py) 为每次调用创建独立 Runner，限制可用工具和委托深度，将子轨迹关联到父调用。[实验入口](../runtime/launch/agent.py) 创建服务、重置环境并完成记录，[Runner](../runtime/runners/agent.py) 向工作流提供决策和执行接口。

## 决策与权限

通用 Agent 的 `decide` 返回三类结果。`call` 提议调用一个或多个工具，Runner 校验权限和预算并返回实际执行结果。`result` 提交结构化判断，供上层流程继续处理。`finish` 结束当前委托。工具权限由角色的 `allowed_tools` 与执行器实际注册的能力共同决定。[决策类型](../core/decisions.py) · [工具注册与调用](../execution/tools/README.md)

RoboDojo 的窗口监督可在执行新窗口时处理先前窗口的筛查结果；RoboCasa 和 RoboTwin 的监督入口使用各自的驱动。调整监督时先核对运行协议及观测所属窗口。[RoboDojo 原生监督](supervision/NATIVE.md) · [监督条件](supervision/EXPERIMENTS.md)

## 扩展工作流

从最接近的参考方法继承配置。在通用配置中用命名组件的 `workflow` 选择流程和参数。自定义工厂返回具备 `context_kind` 和 `run(context)` 的对象；注册表接受内置名称、`package.module:factory` 或 `robouse_rsi.methods` 插件。装配时会检查该流程是否匹配 Runner 的上下文类型。[注册实现](registry.py) · [公共上下文协议](../core/workflows.py)

新增分支时，在工作流中决定下一步，通过上下文调用组件。需要扩大工具权限、增加物理动作或接入新的模型服务时，分别修改对应组件和适配器。验证与干预共用执行证据，但任务成功应以环境原生评分为准。[工具接口](../execution/tools/README.md) · [方法指南](../methods/README.md) · [跨回合实验](../../docs/research-workflows.md)
