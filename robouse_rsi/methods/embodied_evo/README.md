# EmbodiedEVO：探索、冻结与知识复用

**论文：** [arXiv:2610.18867](https://arxiv.org/abs/2610.18867) · **原始代码：** [Einsia/EmbodiedEvo](https://github.com/Einsia/EmbodiedEvo) · **许可与适配：** [来源说明](#来源与实现范围)

`embodied_evo` 在 Playground 阶段由 coding agent 编写控制程序、观察物理反馈并写入 Skill/Lesson；冻结知识后，新的 Test 会话只读这些文件。主 Agent 同时承担决策和知识提炼，程序组件负责执行、版本和权限。

## 准备与运行

默认 [settings.yaml](settings.yaml) 是 LIBERO spatial task 0 的短 Playground 配置，需要对应仿真资产与视觉语言模型服务。在 [runtime.yaml](runtime.yaml) 设置服务，在 [components.yaml](components.yaml) 中选择知识目录与预算。

```bash
robouse-rsi methods run embodied_evo --dry-run
robouse-rsi methods run embodied_evo
```

预览不启动环境或模型；实际运行要求[环境](../../../environment/README.md)准备完成。RoboDojo 使用附着宿主配置 embodied_evo.robodojo.example.json（外部资源 `robouse_rsi/config/embodied_evo.robodojo.example.json`），由匹配的仿真解释器启动 `serve robodojo --rollout agent`，而不是把 attached 配置直接作为独立环境运行。

## 修改配置

| 内容 | [components.yaml](components.yaml) 中的位置（另注除外） |
| --- | --- |
| Agent 指令 | `components.controller.agent.instructions_file` → [controller.md](prompts/controller.md) |
| 允许的执行与知识工具 | `components.controller.agent.allowed_tools` |
| Playground / Test | `components.executor.execution.code_session.phase` |
| 工作库与冻结库 | `code_session.knowledge_root/frozen_root` |
| cell 次数、单次超时、物理步数和总时间 | `code_session.max_executions/timeout/max_steps/wall_timeout` |
| 由 Agent 或外层发布 | `code_session.publication` |
| 总决策、工具调用与策略步预算 | `components.executor.execution` |

表中 `code_session.*` 均位于 `components.executor.execution.code_session` 下。Test 配置还必须同步调整工具权限与知识目录，不能只修改 phase。

## 控制程序

`python.execute` 使用持久 Python namespace，公开 `get_instruction()`、`get_observation()`、`step(action)` 和受阶段约束的 `reset()`。每次 `step` 最多执行一个原生控制步。变量和函数跨提交保留，错误发生前已执行的动作也保留记录。

每次提交保存在 `programs/code-NNNN.py` 及反馈 JSON；`programs/workspace/solution.py` 是最新工作版本。在运行记录中可以对照同次代码提交、观测与执行反馈。一次 cell、一次模型调用与一个控制步分别计数。

RoboDojo 刚体 Playground 的 reset 恢复初始物理快照和本场景动作额度，但保留 Python 变量；总提交次数、累计控制与墙钟时间继续计费。布料／流体快照不支持。其他环境只有实现可靠的同场景恢复后才能开放该操作；Test 始终禁止 reset。

## 知识生命周期

1. Playground 通过 `knowledge.write` 写相对路径 `skills/` 或 `lessons/`，改写保留版本和内容摘要。
2. `knowledge.freeze` 创建含内容哈希的新快照，拒绝覆盖已有快照；Campaign 也可负责冻结。
3. Test 使用 `phase: test`、已冻结目录和新的工作目录；禁止 write/freeze/reset。
4. 新 Agent、新 Python namespace 和新仿真环境读取冻结知识。Skill 源码需在新程序中显式加载或提交，并重新初始化依赖。

知识快照不携带 Playground 的变量、模型历史或物理状态。测试前后应核对同一快照。固定知识保持在 Test 的显式输入中，不因 recent 历史截断而隐式消失。

设置 `ROBOUSE_RSI_ASSETS` 后，可预览外部资产中的多阶段配置：

```bash
robouse-rsi campaign --config "${ROBOUSE_RSI_ASSETS}/robouse_rsi/config/embodied_evo.campaign.yaml" --dry-run
```

准备好场景和服务后去掉 `--dry-run`。阶段设置与输出目录见[研究流程](../../../docs/research-workflows.md)。

## 经验对照

可比较无知识、提炼知识和完整 Playground 公开历史，保持任务、模型、场景与 Test 预算一致。完整公开历史可由 `robouse_rsi.evaluation.records.embodied_evo_history.export_public_history` 导出，在 Test 的 `code_session.context_file/context_sha256` 中显式加载；该条件使用空的 Skills/Lessons 快照，不混用两种经验来源。

导出的公开历史包含执行过的控制代码和智能体写下的经验，隐藏仿真状态与模型系统消息不在导出内容中。要衡量一份快照是否有帮助，在未参与探索的布局上分别运行空快照组和该快照组。[配对实验](../../../docs/paired-knowledge.md)

代码执行复用 `execution/code/session.py`，知识权限与版本在 `context/knowledge/`，阶段调度在 `orchestration/campaign/`。不提供原项目 Docker 编排、非刚体 reset 或自动大规模迁移评测。来源范围见[集成说明](../../../docs/provenance/integration-sources.json)。

## 来源与实现范围

| 项目 | 说明 |
| --- | --- |
| 方法参考版本 | [EmbodiedEvo `689a09b419d2`](https://github.com/Einsia/EmbodiedEvo/tree/689a09b419d2555bf94f7345f58c62969a43739e) |
| RoboUse-RSI 实现 | 依据公开方法独立实现 Playground、知识快照与新 Test 会话，复用共享代码执行和阶段调度 |
| 许可边界 | 上游项目级许可未确定；不迁入其源码、Prompt、任务 recipe 或已学习 Skills/Lessons，保留项与排除项见[集成记录](../../../docs/provenance/integration-sources.json) |

引用 EmbodiedEvo 时，请注明使用 RoboUse-RSI 的独立实现，以及 Playground 和 Test 的场景、预算和快照版本。上游代码的使用条件见上表。
