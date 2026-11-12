# OpenRSI 代码架构

OpenRSI 按能力子系统组织代码。一个子系统集中提供完成一类任务所需的算法、接口、状态和执行机制；方法组合这些能力，共享运行设施管理外部资源和实验记录。

![OpenRSI 子系统架构](../docs/figures/openrsi-architecture.svg)

```text
openrsi/
├── orchestration/  Agent 协作、计划、工作流、监督接管、探索与测试
├── memory/         记忆存储、历史选择、经验检索、上下文、知识提炼与冻结
├── execution/      动作与策略执行、持久代码会话、Skill 和工具调用
├── evaluation/     风险检测、结果验证、记录读取、指标、实验执行与比较
├── robotics/       公共感知、运动学、运动控制、坐标与动作表示
├── methods/        参考方案的组件选择、设置及实验入口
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
| [Memory](memory/README.md) | 从经历与知识生成本轮模型可用的信息，并管理知识发布 | `storage/`、`selection/`、`retrieval/`、`context/`、`knowledge/`、`distillation/` |
| [Execution](execution/README.md) | 将动作、程序或策略调用落实为有预算、有回执的执行 | `actions/`、`policies/`、`code/`、`skills/`、`tools/` |
| [Evaluation](evaluation/README.md) | 形成风险和结果判断，读取证据、运行评测并比较效果 | `detection/`、`verification/`、`records/`、`metrics/`、`runners/`、`comparison/` |
| [Robotics](robotics/README.md) | 提供公共视觉定位、几何测量、IK 与运动控制 | `perception/`、`motion/`、`representations/` |

五个论文功能分类仍可用于说明功能覆盖，但不与代码目录一一对应。尤其“学习与更新”：Orchestration 安排尝试、提炼和测试，Memory 提炼并保存知识，Execution 执行候选程序，Evaluation 提供验证证据。目前没有独立的模型优化/训练子系统，因此不建空的 `learning/`。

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
  → runtime/recording：持续保存交互与产物
  → evaluation/records → UI：读取真实证据
```

图和流程表示运行协作，不表示任意模块都可相互导入，也不表示八种方法可以在所有 benchmark 上互换。各执行器仍保留原有的线程所有权、预算、控制频率、观测及动作契约。

`methods/` 是组件组合的配置层。EMERGE 的角色协作、计划与恢复属于 Orchestration，独立验证属于 Evaluation；RoboICL 的策略属于 `execution/policies/icl/`，历史选择属于 Memory。公共子系统不反向导入方法预设。新增方法默认只修改设置，已有算法无需复制。

## 依赖约束

- `core` 和 `utils` 不依赖业务子系统。
- `robotics` 不依赖任务编排、执行会话、评测运行器或模型服务；通过输入或配置取得机器人参数。
- `memory` 不依赖方法、编排或执行器。提炼模型通过接口注入；冻结计划可读取 `evaluation/records` 保存的证据。
- `integrations` 不导入方法、编排和共享 Runtime；可以使用公共机器人表示以及纯工具协议。
- 工作流只规定顺序和分支，不直接创建线程、子进程或网络连接。执行上下文及子系统运行器负责这些机制。
- UI 依赖记录读取和纯指标，不直接导入执行、方法或模型/环境适配。启动操作通过 CLI 注入的调度接口完成。
- 配置读取和校验不启动模型、仿真器或执行会话；命令行解析只属于 `cli`。

边界由 [架构测试](../tests/test_architecture.py) 和各子系统合同测试检查；相对导入、函数内导入也纳入检查。子系统内部仍区分算法与执行机制，并非把两者混成一个类。

## 扩展与迁移

新增算法放在所属子系统；新增通用调用顺序放在 `orchestration/workflows`；方法的组件选择和参数放在 `methods`；外部模型或环境接入放在 `integrations`。需要新的执行操作时，先定义接口和实际预算/回执行为，再让工作流调用。

本次迁移不保留旧 `components.*`、`analysis.*` 或已搬迁 `runtime.*` 的 Python 转发包。仓库内导入、动态加载、worker 启动、配置和许可索引同步迁移。CLI 命令、运行记录格式及现有预设名称保持不变，包括 `openrsi analysis`。

方法组件迁移也不保留旧的 `methods.roboicl.policy`、`methods.roboprobe.agents` 或 `methods.registry` 转发包。外部 Python 导入需要按 [方法组件迁移表](../docs/method-components-migration-20261112.json) 更新；CLI 和已注册的工作流名称继续使用。新方法模板与八种参考预设都只包含设置、入口说明和包标记。

[逐文件迁移映射](../docs/subsystem-migration-20261112.json) · [方法指南](methods/README.md) · [共享运行设施](runtime/README.md) · [外部接入](integrations/README.md) · [记录格式](runtime/RECORDING.md) · [配置与启动](config/launch/README.md)

固定版本的外部 HexaShell 任务包仍按历史提交路径下载和校验。接入层为其生成仅改写导入语句的临时执行副本，原始资产及哈希不变；适配来源写入方法记录，运行结束清理副本。该适配不会注册旧 Python 包别名。
