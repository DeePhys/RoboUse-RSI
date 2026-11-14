# 按职责组合 Code 与 Model 实现

OpenRSI 的五个功能是 Orchestration、Context、Execution、Evaluation 和 Learning。它们描述系统需要完成什么工作；实际组件决定由程序还是模型完成；运行协议决定它们怎样通信。三者分别配置，不把五个功能强制拆成五个 Agent。

这样组织是为了复用执行、反馈、记忆和记录能力，并在相同任务、模型、工具和预算下替换单个机制。配置一致性和接口测试只能证明装配行为；机制是否提高任务表现，需要实际对照实验。

本文面向需要组合或替换组件的开发者。配置可先通过 `python -m openrsi methods run <方法名> --dry-run` 检查；模型和仿真资源须按所选方法另行准备。

## 三个设计维度

| 维度 | 配置 | 含义 |
| --- | --- | --- |
| 功能职责 | `roles` | orchestration、context、execution、evaluation、learning；可以省略不涉及的职责 |
| 实现 | `components.<name>` | 有名字的实现及其参数；`implementation: code / model` 描述组件实现；功能策略由实际调用关系决定 |
| 通信协议 | `protocol` | 直接返回、工具调用、动作块、任务委托、事件监督 |

一个组件可以承担多个职责；一个职责也可以由多个组件协作完成。例如，RoboICL 的 `policy` 同时绑定 orchestration 和 execution，同一次模型输出完成局部决策和动作生成。HarnessVLA 的模型控制器选择操作，程序执行器执行工具，冻结 VLA 生成底层动作。

`implementation` 不是切换实现的魔法开关。更换实现须一起选择实际工厂、服务、输入输出和权限。例如，把模型控制器改为 code 时必须提供 `agent.factory`；采用独立模型选择器时，需要配置 `context.factory` 和生成服务；让主 Agent 自主管理上下文时，则提供可编辑工作文档和工具，不新增整理模型。

`roles` 不是执行顺序，列表次序也不是流水线。组件只在配置编译时合并一次，多职责绑定不增加模型调用。调用时机仍由工作流和各后端的执行循环控制。

## 代码分工

```text
openrsi/
├── orchestration/  Agent、工作流、计划、恢复、探索与测试阶段
├── memory/         Context：完整记录、历史选择、检索、上下文、知识存储和冻结
├── execution/      工具、动作、策略、代码会话和任务委托
├── evaluation/     检测、验证、诊断、指标与对照分析
├── learning/       从执行证据提炼知识或生成可复用计划
├── methods/        命名组件、职责绑定、提示词及方法独有算法
├── robotics/       通用感知、运动和表示
├── runtime/        服务连接、资源生命周期、记录和产物
├── integrations/   外部模型、环境、机器人和服务协议适配
├── core/           公共数据契约
└── config/         配置继承、组件编译、接口与绑定校验
```

Context 的代码位于 `memory/`，Learning 的提炼实现位于 `learning/distillation/`。探索阶段何时调用学习由 Orchestration 决定；Learning 生成草稿，Memory 检查发布权限并管理版本。保存一份文本不意味着它成为可执行 Skill，也不意味着完成模型参数训练。

依赖上，Memory 不依赖 Learning、执行器或编排；Learning 可以使用记忆协议和记录读取接口，但不启动环境。Agent 装配层注入服务、工具和存储，核心算法不导入具体参考方法。架构测试同时检查函数内导入和相对导入。

## 配置示例

以下是 RoboICL 职责绑定的结构示意，实际参数见 [settings.yaml](../openrsi/methods/robo_icl/settings.yaml)：

```yaml
components:
  history:
    implementation: code
    protocol: direct
    memory:
      factory: openrsi.methods.robo_icl.memory:AnchoredTrajectoryView
      count: 12
      retain_latest: true
  policy:
    implementation: model
    protocol: action_chunk
    execution:
      shots: 1
      # 其余策略、提示词及动作配置见完整方法。
roles:
  context: history
  orchestration: policy
  execution: policy
```

这里的 `roles` 是功能绑定；`agent.role: operator` 或 `context.role: memory` 是 `runtime.yaml` 中的服务绑定，二者不同。多个功能可以共用同一模型服务，但不同职责若单独发起请求，仍会增加调用和成本。

加载路径为 `settings.yaml → 继承与公共预设 → 命名组件校验与编译 → 后端配置 → 原有运行器`。编译器拒绝悬空绑定、未绑定组件、重复绑定、组件争抢同一参数以及已知的不兼容协议。公共预设提供工具 Schema，命名组件填实验参数。`prepare_method().composition` 和 `methods run --dry-run` 展示最终职责绑定；底层配置仍能被原有启动器读取。

这一层目前是配置装配器，不是任意计算图执行器。具体算法由 `factory`、工作流名称和后端配置选择；不能仅凭 `implementation` 标签验证任意第三方工厂内部是否调用模型。

## 通信与真实执行

| 协议 | 当前用途 | 返回及边界 |
| --- | --- | --- |
| `direct` | 程序函数、模型验证器、上下文选择、VLA 调用 | 使用所属子系统接口，不统一包装成聊天消息 |
| `tool_call` | Agent 选择已注册能力；coding agent 提交代码 | 请求参数校验、工具权限、实际反馈；不同后端保留自己的工具协议 |
| `action_chunk` | RoboICL / RoboProbe 直接产生动作 | 记录预测与实际执行步数；不增加一个规划 Agent |
| `delegation` | Agent 将子任务交给另一个程序或模型 Agent | 同一环境、有界子循环、子调用轨迹及真实执行步数 |
| `events` | Spotter 并行监督 | 保留已有筛查、确认、接管、修复验证和交还控制流程 |

普通工具调用执行一个能力；任务委托允许被调用者继续决定多次工具调用。委托通过现有工具协议发起，但有独立的子任务输入、子循环预算、递归深度和父调用关联。取消信号向子循环传播，子 Agent 仅能使用声明的工具。每次委托创建新的子 Agent；当前不提供持久子 Agent 会话或任意并行委托调度。

`completed` 表示调用返回，`finish` 表示 Agent 结束，二者都不能作为任务成功证明。在线验证产生 passed/failed/unknown；重试或结束由工作流决定；benchmark 任务结果用于离线评估。

## Code / Model 的实际扩展入口

| 功能 | 接口与配置 | 已接入的实现 |
| --- | --- | --- |
| Orchestration | `agent.factory`；对象提供 `decide(DecisionInput)`；工作流提供 `run(context)` | ModelAgent、有限步骤 ScriptedAgent、已有顺序/验证恢复工作流 |
| Context | `memory.factory` 选择历史；`context.factory` 提供 `build(...) → DecisionInput` | full/recent/方法 anchor；独立 ModelContext 筛选；主 Agent 编辑 WorkingContext |
| Execution | 已有工具、policy、代码会话配置；`execution.delegates` | 程序控制、LLM 动作、冻结 VLA/WAM；程序或模型子 Agent |
| Evaluation | `verification.verification.evaluator.factory` 提供 `verify(...)` | SubgoalVerifier 模型判断；FeedbackVerifier 程序检查回执 |
| Learning | 独立提炼器的 `extract(...)`，或主 Agent 读取经历后调用 `knowledge.write` | 模型/程序提炼；Agent 内生成知识；程序生成 grounded plan |

程序和模型实现使用同一功能契约，但各功能没有被强行统一成一个 `Agent` 基类。读取上下文、执行物理动作和发布知识具有不同的副作用和返回格式，保持专用接口更容易检查。

ModelContext 只选择已有证据，不改写原始记录；它接收历史选择器给出的候选集，不能找回先前已经被过滤的记录。因此示例先把候选历史设为 full。新增模型选择会增加上下文调用，不能忽略其成本。FeedbackVerifier 只识别执行失败，正常回执返回 unknown；它不是通用视觉成功检测器。

独立经验提炼器的代码和模型输出经过草稿协议、文件名、证据引用和置信度检查，再交给发布流程。主 Agent 的 `knowledge.write` 走 WorkspaceKnowledge 的路径、权限、版本和冻结协议；它不强制通过独立提炼器，也不自动验证知识内容正确。模型提炼内容是否正确仍需要效果实验。`learning.factory` 是启动阶段的 campaign 配置钩子，与在线 `distiller.factory` 不同。

## 八种参考方法如何表达

此表描述当前仓库的装配，不声称替代各论文的完整实现或实验协议。

| 方法 | 关键组合 | 保持的边界 |
| --- | --- | --- |
| RoboProbe | 模型 policy 同时承担局部编排与动作生成；程序选择历史 | 无额外规划请求，无强制知识更新 |
| RoboICL | 同一模型 policy + 专家示范 + 程序 anchor 记忆 | 1-shot 和 zero-shot 仍是显式配置对照 |
| PyRUA-Lean | 模型 coder + 程序 cell 循环和持久会话 | 代码内部控制与下一轮模型决策分开 |
| HexaShell | 模型 coder + 程序 API、图像窗口和持久会话 | API 权限来自实际注册；不自动开启知识学习 |
| HarnessVLA | 模型 controller + 程序工具执行 + 模型 VLA + 程序经验存储 | 探索、总结开关保持原值；不混入其他参考方法的工作流 |
| EMERGE | 模型 controller / verifier + 程序计划恢复、历史管理和工具 | 当前历史整理是程序实现；模型通过工具写事实，不虚构独立记忆模型 |
| Spotter | 程序窗口编排与阈值规则 + 模型评审 + 策略执行 | 按窗口筛查和接管；同步或有界异步由配置选择 |
| EmbodiedEVO | 模型 controller 同时编排与写知识 + 程序会话、存储、冻结 | fresh agent / 只读测试继续由既有阶段协议约束 |

## 扩展范围

自定义 Agent、ContextBuilder、Evaluator 和任务委托接入通用 `agent` 运行协议。原生工具会话自行维护历史，不能附加 ModelContext 或 WorkingContext；ICL、native cells、motion、window supervision 保留各自协议。不兼容的组合需要实现适配器，不能只更改配置名称。

主 Agent 自主管理上下文的操作、版本和预算见 [Context 指南](../openrsi/memory/context/README.md)。方法可以复用公共基础操作，再通过 Prompt、规则或自定义工厂决定如何使用；一个功能由谁决策，应根据实际调用关系判断，而不只看 `implementation` 标签。

[配置示例](../openrsi/methods/examples/README.md)提供程序 Agent、模型上下文、程序验证器和任务委托。组件级成本归因、任意计算图调度和完整模型参数训练不属于当前配置装配器的能力。
