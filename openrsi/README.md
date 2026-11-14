# OpenRSI 代码架构

OpenRSI 按能力子系统组织代码。一个子系统集中提供完成一类任务所需的算法、接口、状态和执行机制；方法组合这些能力，共享运行设施管理外部资源和实验记录。

五类功能职责与 Code/Model 实现分别配置；一个组件可以承担多个职责。完整设计与通信边界见 [功能组合](../docs/functional-composition.md)，程序/模型策略与基础操作的关系见 [补充审查](../docs/agent-controlled-functions.md)。

```text
openrsi/
├── orchestration/  Agent 协作、计划、工作流、监督接管、探索与测试
├── memory/         记忆存储、历史选择、经验检索、上下文、知识发布与冻结
├── execution/      动作与策略执行、持久代码会话、Skill 和工具调用
├── learning/       经验提炼、证据校验、可复用计划生成
├── evaluation/     风险检测、结果验证、记录读取、指标、实验执行与比较
├── robotics/       公共感知、运动学、运动控制、坐标与动作表示
├── methods/        共享配置结构、参考方案及方法独有扩展
├── runtime/        共享服务、进程启动、环境宿主、记录与数据产物
├── integrations/   模型、供应商、benchmark、隔离和传输适配
├── core/           跨系统数据类型与接口契约
├── config/         配置读取、纯校验、默认值、预设和提示资源
├── cli/            命令解析与分发
├── ui/             实验配置、运行操作与证据展示
├── assets/         资产下载与校验
└── utils/          无业务依赖的基础函数
```

## 能力归属

| 子系统 | 完整职责 | 主要入口 |
| --- | --- | --- |
| [Orchestration](orchestration/README.md) | 组织决策、执行、监督、恢复及实验阶段 | `agents/runner.py`、`workflows/`、`supervision/`、`campaign/` |
| [Memory](memory/README.md) | 从经历与知识生成本轮模型可用的信息，并管理知识发布 | `storage/`、`selection/`、`retrieval/`、`context/`、`knowledge/` |
| [Execution](execution/README.md) | 将动作、程序或策略调用落实为有预算、有回执的执行 | `actions/`、`policies/`、`code/`、`skills/`、`tools/` |
| [Evaluation](evaluation/README.md) | 形成风险和结果判断，读取证据、运行评测并比较效果 | `detection/`、`verification/`、`records/`、`metrics/`、`runners/`、`comparison/` |
| [Learning](learning/README.md) | 从实际证据提炼知识或生成可复用计划 | `assembly.py`、`interfaces.py`、`distillation/`、`validation.py` |
| [Robotics](robotics/README.md) | 提供公共视觉定位、几何测量、IK 与运动控制 | `perception/`、`motion/`、`representations/` |

五类职责对应 Orchestration、Context、Execution、Evaluation、Learning。Context 继续由 `memory/` 提供；[Learning](learning/README.md) 独立承接经验提炼和从执行证据生成计划。Orchestration 安排学习时机，Learning 提议新内容，Memory 管理保存、发布和冻结。

Skill 的内容、来源和冻结版本由 `memory/knowledge` 管理；可执行 Skill 的调用位于 `execution/skills`。文本 Lesson/Skill 不会仅因保存就成为可执行策略。

## 方法与子系统如何协作

```text
CLI / config / methods
  → orchestration/assembly：绑定角色、选择能力和工作流
  → orchestration：组织当前任务或外层 Campaign
      ↔ memory：写入经历，选择和组装上下文
      → execution：执行工具、代码、动作或策略
          → robotics：感知与运动算法
          → integrations：模型、环境和协议适配
      ↔ evaluation：根据真实反馈判断、验证和比较
      → learning：从证据产生候选知识或计划 → memory：发布与冻结
  → runtime/recording：持续保存交互与产物
  → evaluation/records → UI：读取真实证据
```

图和流程表示运行协作，不表示任意模块都可相互导入，也不表示八种方法可以在所有 benchmark 上互换。各执行器仍保留原有的线程所有权、预算、控制频率、观测及动作契约。

`methods/` 使用共享配置结构选择可选组件，也保存方法独有算法。RoboICL 的 anchor 在其方法目录；计划、检查和恢复的公共机制在 Orchestration，EMERGE 通过配置选择这些机制。方法也可以提供 Python 装配函数，直接使用公共构造接口，见 [example/assembly.py](methods/example/assembly.py)。

## 装配与调用边界

Agent 方法通过 `orchestration/assembly` 创建依赖，返回 `AgentComponents`，随后由公共 `AgentRunner` 执行。`AgentWorkflow` 只推进决策循环和检查恢复预算；控制器、验证器和工具在装配阶段注入。它不再承担组件装配。

```text
settings.yaml / methods.build()
  → AgentComponents：agent、tools、memory、context_builder、workflow
  → AgentRunner：预算、取消、回执、完整记忆与运行记录
      → ContextBuilder → Agent → ToolAccess → 功能实现
      → Workflow 根据实际反馈决定继续、恢复或结束
```

`MemoryContext` 负责组织决策输入。自定义上下文不改变完整记忆的保存，也不改变执行器的控制频率。`ToolView` 给不同调用者提供同一工具集合的不同子集，拒绝越权调用，而不是复制功能实现。

知识读写由 `execution/tools/knowledge.py` 包装独立的 `WorkspaceKnowledge`。普通 Agent 可直接获得这些工具；代码执行器接收同一知识对象，不再要求它创建或注册知识工具。旧的代码会话构造参数保留兼容入口。

在线验证器只使用注入的生成服务和纯 JSON/schema 校验，不依赖决策 Agent 类或 Runtime 实现。验证器只返回判断；恢复和控制转移由工作流处理。真实控制仍由执行器的所属线程完成。

当前 Python 装配入口针对 Agent 运行协议。动作对话、native cells、运动控制和并行监督仍保留各自的运行上下文；这些适配不是任意可互换的执行器。新增任务委托支持同一环境中的有界子 Agent 工具循环，程序与模型子 Agent 共用回执和权限。它不提供任意图调度；方法预设也不会自动加入其他方法的工作流。

## 依赖约束

- `core` 和 `utils` 不依赖业务子系统。
- `robotics` 不依赖任务编排、执行会话、评测运行器或模型服务；通过输入或配置取得机器人参数。
- `memory` 不依赖 Learning、方法、编排或执行器；负责记录、上下文和知识存储。
- `learning` 使用注入的生成服务及记忆协议；可以读取 `evaluation/records` 保存的证据，不启动环境或执行动作。
- `integrations` 不导入方法、编排和共享 Runtime；可以使用公共机器人表示以及纯工具协议。
- 工作流只规定顺序和分支，不直接创建线程、子进程或网络连接。执行上下文及子系统运行器负责这些机制。
- UI 依赖记录读取和纯指标，不直接导入执行、方法或模型/环境适配。启动操作通过 CLI 注入的调度接口完成。
- 配置读取和校验不启动模型、仿真器或执行会话；命令行解析只属于 `cli`。

边界由 [架构测试](../tests/test_architecture.py) 和各子系统合同测试检查；相对导入、函数内导入也纳入检查。子系统内部仍区分算法与执行机制，并非把两者混成一个类。

## 扩展与迁移

新增通用能力放在所属子系统；方法独有算法、组件选择和参数放在 `methods`，并通过接口接入；外部模型或环境接入放在 `integrations`。需要新的执行操作时，先定义接口和实际预算/回执行为，再让工作流调用。

本次迁移不保留旧 `components.*`、`analysis.*` 或已搬迁 `runtime.*` 的 Python 转发包。仓库内导入、动态加载、worker 启动、配置和许可索引同步迁移。CLI 命令、运行记录格式及现有预设名称保持不变，包括 `openrsi analysis`。

方法扩展调整后的路径见 [迁移表](../docs/method-extension-migration-20261112.json)。九个配置包（八种参考方案及 example）共享 schema v3 `template.yaml`、命名组件和职责绑定；使用 `methods run <name>` 统一启动，实际运行器继续遵守各自协议。

[逐文件迁移映射](../docs/subsystem-migration-20261112.json) · [方法指南](methods/README.md) · [共享运行设施](runtime/README.md) · [外部接入](integrations/README.md) · [记录格式](runtime/RECORDING.md) · [配置与启动](config/launch/README.md)

固定版本的外部 HexaShell 任务包仍按历史提交路径下载和校验。接入层为其生成仅改写导入语句的临时执行副本，原始资产及哈希不变；适配来源写入方法记录，运行结束清理副本。该适配不会注册旧 Python 包别名。
