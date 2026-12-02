# Context：记忆、检索与输入组装

方法配置通过 `roles.context` 指定上下文组件。它从记忆、示范和知识中选择信息，结合当前观测组装本轮输入。经验提炼由 [Learning](../learning/README.md) 完成，调用时机由 [Orchestration](../orchestration/README.md) 决定。

## 三类内容

| 内容 | 保存什么 | 生命周期 |
| --- | --- | --- |
| 交互记忆 | 观测、模型请求、实际执行反馈与子调用 trace | 当前 episode；原始证据写入实验记录 |
| 工作上下文 | 当前决策需要的历史、摘要、计划和假设 | 随决策更新；摘要不能代替原始观测 |
| 可复用知识 | Skill、Lesson、经验文档与动作配方 | 显式发布、版本化、冻结后供其他运行读取 |

默认不附带学习好的经验或任务解法。空库检索返回空结果；专家示范、经验库和技能文档须在配置中显式提供，或由探索生成。只开启记忆不会启动学习或更新模型参数。

## 保存与选择

```text
真实请求 + 观测 + 执行反馈
  → 输入协议 → MemoryUnit → 完整存储
  → 历史选择 / 经验检索 → 上下文构造 → 模型请求
```

`MemoryUnit` 保存以下信息；方法没有使用的内容可以为空，不补造观测或执行结果：

| 字段 | 含义 |
| --- | --- |
| `observation_before / observation_after` | 前后观测引用，关联图像、状态和控制步 |
| `events` | proposal、feedback、annotation：请求、实际反馈和附加说明 |
| `execution` | 预测与实际执行步数、丢弃动作、中断与意图 |
| `id / episode_id / provenance` | 单元身份、所属轨迹和来源 |

一次策略委托可以执行许多控制步，但仍是一条上层交互。详细 trace 单独关联；零步感知、动作拒绝和工具错误也可形成记忆。相同步号不意味着相同观测，存储按快照引用区分。

| 选择方式 | 行为 | 实现或接口 |
| --- | --- | --- |
| full | 保留全部候选交互 | [方法模板](../methods/template.yaml) |
| recent | 保留最近若干完整交互 | [近期历史](selection/recent.py) |
| 指定索引 | 保留或跳过指定序号，再按设置保留最新记录 | [RoboProbe 设置](../methods/robo_probe/components.yaml) |
| anchor | 按实际控制区间选中历史，省略区间以 GAP 表示 | [RoboICL 历史选择](../methods/robo_icl/memory.py) |
| 模型选择 | 模型从候选历史中选择原始索引 | [模型筛选](selection/model.py) |
| Agent 编辑 | Agent 重写工作文档，并可读回原始记忆 | [工作上下文](assembly/README.md) |

动作策略的每次决策只选择一次历史，选中的交互和带 GAP 的轨迹消息来自同一份视图。`records()` 可读取完整回合。

这些方式改变模型输入，不删除原始档案。anchor 算法属于 `methods/robo_icl/memory.py`；库提供存储、选择接口和 GAP 渲染。不同运行协议使用不同选择器，不能仅靠替换名称互换。

## 接入代码

| 场景 | 入口 | 调用 |
| --- | --- | --- |
| 普通动作 episode | `InteractionMemory` | `append(interaction)`、`context_items(observation)` |
| Agent 工具调用 | `ToolMemory` | `append(tool_result)`、`context(observation)` |
| 有序动作对话 | `TrajectoryMemory` | `capture(...)`、`render(...)` |

接口与选择器定义在 [memory/definition/selection.py](memory/definition/selection.py)。运行器负责将真实反馈写入记忆，再把选择结果交给 [ContextBuilder](assembly/README.md)。进程内 `reset()` 清空当前 episode；实验记录可离线读取，但不提供整个 Agent、仿真和模型会话的自动恢复。

## 跨任务知识

RoboUse-RSI 提供两种知识格式，共用绑定、冻结和校验的生命周期：

| 格式 | 内容和访问方式 |
| --- | --- |
| `experience_corpus` | `MEMORY.md` 索引、全局/任务类文档、成功任务配方；Agent 通过文件工具按需读取 |
| `skills_lessons` | `skills/` 和 `lessons/` 文本或代码；通过 `knowledge.read/write` 访问 |

[经验库与快照导入](knowledge/corpus.py) 统一管理已发布的文档、探索草稿和内容快照。文件经验库的探索模式只写当前尝试的 inbox；发布时保留来源证据和冲突版本。测试使用只读库与固定快照。基础经验检索采用词项匹配，不提供默认向量检索。

[WorkspaceKnowledge](knowledge/workspace.py) 的写模式允许修订知识并保留版本；读模式核验冻结文件并拒绝写入。冻结只固定内容，不冻结 Python 变量、模型会话或仿真状态，也不证明知识正确。文本 Skill 的保存与可执行 Skill 的调用是两件事，执行能力由 [Execution](../execution/README.md) 提供。

```bash
python -m robouse_rsi memory corpus import --root /path/to/corpus --output data/memory/imported
python -m robouse_rsi memory corpus snapshot --root data/memory/imported --output runs/memory-snapshot.json
```

这里的 `/path/to/corpus` 必须替换为已有经验库，输出使用新目录。生产、冻结和测试的完整配置见[研究流程](../../docs/research-workflows.md)。

## 模块位置

迁移自定义 Python 组件时，历史选择器从 `robouse_rsi.context.selection` 导入，交互记忆从 `robouse_rsi.context.memory` 下的对应模块导入，输入构造器位于 `robouse_rsi.context.assembly`。方法 YAML 通过 `roles.context` 绑定组件。自定义 Python 组件从 `context.protocols.encoding` 导入 `encode_context`，从 `context.knowledge.corpus` 导入 `ExperienceCorpus` 和 `CorpusAccess`。

| 目录 | 职责 |
| --- | --- |
| [memory/definition/](memory/definition) | 单元、观测引用、选择器和协议定义 |
| [memory/ingestion/](memory/ingestion)、[protocols/](protocols) | 输入校验、格式转换与所选视图编码 |
| [memory/storage/](memory/storage) | 单元、观测、文件记忆库与访问范围 |
| [selection/](selection)、[retrieval/](retrieval) | 历史选择与知识检索 |
| [assembly/](assembly/README.md) | 组装模型输入，处理消息、证据和图像预算 |
| [working.py](working.py) | 维护可逐轮修订的工作上下文 |
| [knowledge/](knowledge) | 跨回合经验库、Skill/Lesson、发布与冻结 |

RoboDojo 专属示范的 HDF5 读取、校准检查和动作转换位于 [Benchmark 接入](../integrations/benchmarks/references/robodojo)。模型历史选择器通过注入的生成服务工作。
