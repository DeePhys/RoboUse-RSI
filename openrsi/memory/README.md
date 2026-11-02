# Memory 使用指南

Memory 保存执行过程中发生的事，并决定下一次给模型看哪些历史。`context` 负责把选出的内容拼成模型输入，`services` 负责发送请求。

```text
观测 + 动作请求 + 实际反馈
  → 输入协议 → MemoryUnit → 存储
  → full / anchor 选择 → 输出协议 → context → LLM
```

## 先选一个入口

| 使用场景 | 入口 | 写入 / 读取 |
| --- | --- | --- |
| 普通 episode，完整保留历史 | `InteractionMemory()` | `append(interaction)` / `context_items(current_observation)` |
| 普通 episode，用 anchor 选择历史 | `AnchoredInteractionMemory(capacity=25, maximum=200)` | 同上；容量用于历史选择，不删除原始记录 |
| 通用 Agent 调用原语或 VLA/WAM | `ToolMemory()` | `append(tool_result)` / `context(current_observation)` |
| ICL 的工具调用消息 | `TrajectoryMemory` / `AnchoredTrajectoryMemory` | `capture(...)` / `render(...)`，由 ICL runtime 负责接入 |

默认 `full` 不采样。`AnchoredInteractionMemory` 默认保留最新执行片段；直接使用 `AnchoredTrajectoryMemory` 时，需要显式设置 `retain_latest=True` 才有这一行为。

## 一次交互写入什么

内部统一存成 `MemoryUnit`，不同 benchmark、LLM API 的格式通过协议转换。

| 信息 | 示例：第 40 步发出动作，第 47 步中断 |
| --- | --- |
| 前后观测 | 第 40、47 步的图像与机器人状态；单元保存观测引用，图像不塞进动作字段 |
| 动作请求 `proposal` | 模型提出 10 步动作，意图是“抬起物体” |
| 执行反馈 `feedback` | 实际执行 7 步，控制器报告中断及原因 |
| 执行信息 `execution` | 请求 10 步、执行 7 步、丢弃 3 步；区间为 `[40,47)` |
| 附加事件 `annotation` | 调用方提供的检测、干预事件等；不是每次交互都有 |
| 标识与来源 | episode、单元 ID、协议、来源，以及用于关联请求与反馈的 ID |

**模型提出了动作，不代表动作已经执行。** 未执行的 3 步不能写成执行事实。同一步也可能有不同观测或零步拒绝反馈，不能仅按步号覆盖旧内容。

普通 episode 输入 `Interaction`；通用 Agent 输入 `ToolResult`；ICL 工具消息由协议解析成上述事件。一条 `policy.run` 可以执行几十个控制步，仍是一个上层交互；内部 trace 单独关联，可通过 `memory.inspect` 查询。

## Anchor 如何选择：一个可运行的例子

下面只构造示意记录，不启动模型或机器人。每段记录 5 个控制步，共记录到第 55 步：

```python
from openrsi.core.types import Action, ActionChunk, ExecutionReceipt, Interaction, Observation
from openrsi.memory.episode import AnchoredInteractionMemory

memory = AnchoredInteractionMemory(capacity=25, maximum=200)
for start in range(0, 55, 5):
    before = Observation(instruction="拿起物体", step=start)
    after = Observation(instruction="拿起物体", step=start + 5)
    proposal = ActionChunk(tuple(Action("left", "hold") for _ in range(5)))
    receipt = ExecutionReceipt(5, 5, "completed", final_step=start + 5)
    memory.append(Interaction(before, proposal, receipt, after))

print(len(memory.units()))  # 原始记录仍有 11 段
print([(x.observation.step, x.result_observation.step) for x in memory.context()])
items = memory.context_items(after)  # 含观测、动作、反馈和 GAP，交给 context 组装
```

选中区间为 `[(0,5), (5,10), (15,20), (20,25), (30,35), (35,40), (45,50), (50,55)]`。

选择规则是：

1. 固定锚点为 `i * maximum // capacity`。本例给最新片段留一个名额，所以 `i=0…23`，锚点为 `0, 8, 16, 24, 32, 40, 48, 56, …, 184`。
2. 保留满足 `start < anchor <= end` 的整段交互；锚点 0 特别保留从第 0 步开始的片段。锚点落在片段内，不要求恰好有该步的观测消息。
3. 额外保留最新执行片段，本例为 `50–55`；尚未到达的锚点不产生历史。

| 执行片段 | 本轮是否保留 | 原因 |
| --- | --- | --- |
| 0–5、5–10 | 保留 | 分别命中锚点 0、8 |
| **10–15** | **GAP** | 未命中锚点 |
| 15–20、20–25 | 保留 | 分别命中锚点 16、24 |
| **25–30** | **GAP** | 未命中锚点 |
| 30–35、35–40 | 保留 | 分别命中锚点 32、40 |
| **40–45** | **GAP** | 锚点 40 属于前一段，下一锚点是 48 |
| 45–50 | 保留 | 命中锚点 48 |
| 50–55 | 保留 | 最新片段 |

这解释了为什么还没累计到 25 段，也会出现 GAP：**容量控制固定锚点的分布，不是“满 25 段才开始裁剪”**。最新片段的位置随执行推进而变化，例如到第 60 步时，50–55 不再是最新且未命中锚点，就会被省略。

实际 GAP 位置取决于 `maximum`、容量和真实执行区间；换成每轮 10 步，不能沿用上表。未提供 `maximum` 时，选择器使用固定间隔的备用锚点。

## GAP 相比正常历史少了什么

以工具消息协议中的 `40–45` 为例：

| 内容 | 正常保留 | 被 GAP 替代 |
| --- | --- | --- |
| `function_call` | 完整工具名和动作参数 | 不发送该片段的原始调用 |
| `function_call_output` | 完整执行回执 | 不发送原始回执，只保留已提供的执行摘要字段 |
| 观测、图像及附加消息 | 按该路径的记录/渲染配置发送 | 省略该片段专属内容；相邻保留片段需要的边界观测仍可能出现 |
| 区间说明 | 调用与回执表达实际执行范围 | `<TRAJECTORY_GAP>` 标明 `[40,45)`，可带步数、动作意图、中断等摘要 |

因此，anchor 导出的尾部可以是这样（简化展示，不是完整请求文件）：

```text
user：第 40 步观测
user：<TRAJECTORY_GAP>省略 [40,45)，附已有执行摘要</TRAJECTORY_GAP>
user：第 45 步观测
function_call：act，提出 45→50 的动作
function_call_output：对应执行回执，实际执行 5 步
user：第 50 步观测
function_call：act，提出 50→55 的动作
function_call_output：对应执行回执，实际执行 5 步
user：第 55 步观测
```

**观测依然间隔 5 步，不代表 GAP 没有作用：被省略的是两次观测之间的动作请求和详细反馈，而不是必须把两端观测一起删掉。** `role/content` 只是消息包装，不等于一个动作；一次工具调用也可以包含多个动作。

GAP 摘要不是视觉结果或任务成功证明。被省略的片段仍保存在本轮存储中。full 保留所有已捕获交互，但不意味着每个仿真帧都会作为图片发给 LLM，图像采样是另外的配置。

## 最后怎样拼成 LLM 输入

RoboDojo ICL 路径的组装关系为：

```text
instructions：任务规则、动作约定等
 tools：act 的参数 schema
 input：固定前缀（任务信息、按配置加入的标定和示范）
        + 当前轨迹：初始观测 → 选中的调用/回执/观测，或 GAP → 当前观测
        + 尚未提交进记忆的反馈尾部（例如零步拒绝，供本轮纠正）
```

zero-shot 没有示范；anchor 选择当前轨迹，不修改固定示范前缀。相同的边界观测会去重，同一步但内容变化的观测仍保留。零步事件会随选中的后续片段输出，当前末尾的零步反馈也会保留，不是把所有旧事件都无条件发给模型。

通用 Agent 则把当前观测、选中历史、反馈、触发原因和允许的能力组装为 `prompt / images / schema`，不一定呈现为上述 `function_call` 格式。**内部记忆单元相同，最终模型输入形式由输出协议和 context 决定。**

## 跨任务经验与当前边界

当前轨迹之外，还可以显式检索经验文件：`global/`、`tasks/<task-key>/`、`task_classes/<class-key>/`。任务/任务类文档需声明对应的 `scope` 和 `scope_key`；当前使用词项匹配，不是向量检索。

```bash
python -m openrsi memory select --task CoffeeSetupMug --task-class grasp --instruction 'pick up a mug'
python -m openrsi memory reference --help
```

经验和示范不会自动进入所有 Agent 的输入，需要调用方检索后交给 context。跨任务自动提炼、经验晋升和持续学习闭环尚未完成。

运行时读取进程内的记忆，不会每轮重新读取之前的 `run.json`、请求文件或轨迹日志；这些文件用于记录与分析。`reset()` 清空当前 episode 的记忆，进程重启后的自动恢复尚未实现。

## 代码在哪里

| 部分 | 职责 |
| --- | --- |
| [definition](definition) | 定义 MemoryUnit、事件、观测引用和协议 |
| [memory_in](memory_in) / [protocols](protocols) | 将 Interaction、工具结果和外部消息转换为内部单元并校验 |
| [management](management) | 保存单元、观测和经验库，处理重置及发布 |
| [memory_out](memory_out) | 选择 full/anchor 历史、检索经验并导出视图 |
| [context](../context/README.md) | 将选出的记忆与任务、示范、图像拼成模型输入 |

入口与上述流程对应的实现见 [episode.py](episode.py)、[tool_memory.py](tool_memory.py)、[轨迹选择器](memory_out/trajectory.py)及[工具消息协议](protocols/tool_calls.py)。
