# 算法组件

组件实现可复用能力，通过注入的接口获取输入或发起调用；不启动模型/仿真进程，不拥有实验循环。

| 包 | 负责什么 |
| --- | --- |
| [agent](agent/README.md) | 一次决策：返回工具调用、结构化结果或结束委托 |
| [context](context/README.md) | 组装模型输入、图像与历史，不决定保存哪些记忆 |
| [memory](memory/README.md) | 统一记忆单元、输入转换、存储管理和检索输出 |
| [detection](detection/README.md) | 判断当前状态、动作跟踪和检测结果 |
| [intervention](intervention/README.md) | 根据检测与上下文生成干预决定/计划 |
| `planning/` | 当前任务及恢复分支的活动计划状态；与历史交互记忆分开 |
| [tools](tools/README.md) | 能力注册、参数校验；处理函数由 Runtime 注入 |
| [actions](actions/README.md) | 动作表示转换、候选请求和结果校验 |
| [perception](perception/grasp.py) | 抓取等感知算法 |

添加一种算法，通常只需实现对应组件协议，再由运行装配注入；改变“何时调用”应修改 [methods](../methods/README.md)。例如，检测器输出风险，流程中的升级规则决定一次风险是否足以触发专家复核。

## 算法与流程怎样配合

| 研究改动 | 算法组件 | 流程方法 |
| --- | --- | --- |
| 记忆压缩 | 实现压缩、检索和输出转换 | 在支持相应操作的执行上下文中安排调用时机 |
| 风险监督 | 根据观测给出检测结论 | 安排检测频率、连续风险确认和专家升级 |
| 恢复 | 根据事件生成替换动作或恢复计划 | 决定执行、重规划、验证或终止的顺序 |
| 经验更新 | 提炼、校验、保存经验与 Skill 配方 | 决定每次尝试后是否提炼、发布和继续尝试 |

Runtime 装配组件，并通过 `core` 接口向方法提供操作。新增单项算法一般无需新增 Workflow；需要改变执行顺序时再扩展方法。工作流的 `context` 是运行接口，与本目录下的模型上下文组件不同。


组件不得导入 `runtime`、`integrations` 或 `methods`。模型/benchmark 的格式转换由接入层负责，共同类型放在 `core`。

共享类型见 [Core](../core/README.md)，运行装配见 [Runtime](../runtime/README.md)，外部连接见 [Integrations](../integrations/README.md)。

## 按能力命名与组合

参考方法名保留在方法预设、配置和来源说明中；复用组件使用能力名称，不为每个方案复制一套实现。

| 能力 | 实现 | 由谁决定调用时机 |
| --- | --- | --- |
| 子目标验证 | `detection/subgoal.py::SubgoalVerifier` | `methods/workflows/verified_agent.py` 决定动作后验证、连续失败计数及停止 |
| 工作知识与不可变快照 | `memory/workspace.py::WorkspaceKnowledge` | 方法选择读写权限与发布时机，组件执行路径、内容和哈希校验 |
| 当前计划注入 | `agent/planning.py::PlanningAgent` | 工作流验证与规划共享当前计划；组件不控制恢复循环 |
| 持久代码执行 | `runtime/code_session.py::PersistentCodeSession` | 方法选择知识权限/reset权限；runtime执行预算、取消和资源清理 |

旧的 `EmergeAgent`、`EvoKnowledge`、`EvoSession` 入口已删除，不提供旧模块重导出。相关来源、版权与许可证声明仍保留；方法名出现在来源注释中不表示运行时依赖该项目。
