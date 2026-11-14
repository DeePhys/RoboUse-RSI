# Memory：记忆、知识与上下文

`storage/` 管理存储，`ingestion/` 校验输入，`selection/` 选择历史和示范，`retrieval/` 检索经验，`context/` 组装模型输入，`knowledge/` 管理 Skill/Lesson、快照与发布。经验提炼和相对计划生成位于独立的 `learning/`。通用知识校验与运行中的 Agent 分离；是否探索、何时冻结由工作流决定。

模块提供记忆算法，不预置历史经验。默认检索空库返回空结果；已有经验须由实验生成或显式导入。

Memory 保存观测、动作请求和实际反馈，并选择下一轮提供给模型的历史。内部使用统一的 `MemoryUnit`；输入/输出协议处理格式转换，`memory/context` 组装模型输入，由 Runtime 绑定的外部服务发送请求。

```text
Interaction / ToolResult / 工具消息
  → 输入协议 → MemoryUnit → 存储 → 完整历史 / 时间采样选择 → 输出协议 → context
```

## 与流程方法的关系

Memory 定义保存什么、怎样转换和选择记忆；[Orchestration](../orchestration/README.md) 决定调用时机。当前 Agent 的交互写入封装在 `orchestration/agents/runner.py` 的执行接口中。

使用已有经验和生成新经验是不同的运行设置：`agent` 可以通过工具只读检索经验；`exploration` 外循环按 `attempt → reflect → publish` 调用执行接口，在尝试之间更新经验。方法选择调用时机，记忆组件与 Runtime 校验草稿和发布条件。启用记忆不会自动启动探索或训练模型。

## 记忆选择方式

| 方法 | 提供给模型的历史 |
| --- | --- |
| **完整历史记忆（full）** | 全部已记录的交互 |
| **时间采样记忆（anchor）** | 按固定时间间隔选中的历史交互，以及最新交互；省略区间用 GAP 标记和摘要表示 |

本文用“时间采样记忆”描述这套选择方法。代码中的 `anchor` 是决定保留哪些交互的时间采样点（锚点）；`GAP` 是省略区间的标记与摘要，不是另一种记忆选择方法。采样保留完整交互片段，不是单独抽取某一帧图片。

## 接口

| 场景 | 入口 | 写入 / 读取 |
| --- | --- | --- |
| 普通 episode，完整历史记忆 | `InteractionMemory()` | `append(interaction)` / `context_items(current_observation)` |
| 普通 episode，时间采样记忆 | `AnchoredInteractionMemory(capacity=25, maximum=200)` | 同上；不删除底层记录 |
| 通用 Agent 的原语、VLA/WAM 调用 | `ToolMemory()` | `append(tool_result)` / `context(current_observation)` |
| ICL 工具调用消息 | `TrajectoryMemory` / `AnchoredTrajectoryMemory` | `capture(...)` / `render(...)`，由 ICL runtime 接入 |

完整历史记忆（`full`）默认保留全部已捕获交互。`AnchoredInteractionMemory` 默认保留最新片段；直接使用 `AnchoredTrajectoryMemory` 时需显式设置 `retain_latest=True`。

## 记忆数据结构

| 字段 | 内容 |
| --- | --- |
| `observation_before / observation_after` | 前后观测引用，关联图像、机器人状态和步号 |
| `events: proposal` | 模型提出的动作或工具请求，包括完整参数 |
| `events: feedback` | 实际执行结果、控制器反馈或工具返回值 |
| `events: annotation` | 调用方提供的检测、干预或其他附加事件 |
| `execution` | 实际执行步数、已知的预测/丢弃步数、意图及中断信息 |
| `id / episode_id / provenance` | 单元标识、所属轨迹和来源 |

预测与执行分开记录：未执行的动作不能写成执行事实。同一步可能存在不同观测或零步反馈，存储用快照引用区分，不只按步号覆盖。

一次 `policy.run` 可包含多个控制步，但仍是一条上层交互；内部执行 trace 单独关联，可通过 `memory.inspect` 查询。

## 实跑案例

**2026-11-02，RoboDojo `align_blocks`，Codex / `gpt-6-astra` / `xhigh`，zero-shot，seed=0，layout=0。**每轮预测 10 步、最多执行 10 步，时间采样间隔 25 步。完整输入、输出和采样记录见 [时间采样记忆案例](../../docs/examples/memory-anchor-20261102/README.md)。

| 配置 | 实际值 |
| --- | --- |
| 记忆容量 / 任务步数上限 | `capacity=8` / `maximum=200` |
| 时间采样点（锚点） | `[0,25,50,75,100,125,150]` |
| 最新片段 | `retain_latest=true`，预留 1 个名额 |
| GAP 前请求 | 第 3 轮，第 20 步 |
| 首次含 GAP 请求 | 第 4 轮，第 30 步 |
| 测试范围 | 取得首个 GAP 请求及响应后停止；最后观测第 31 步，未完成任务 |

### 时间采样与上下文拼接

时间采样点（代码中的 `anchor`）按 `i * maximum // capacity` 计算。启用 `retain_latest` 时预留一个最新片段名额；保留满足 `start < anchor <= end` 的整段交互，锚点 0 特别保留首段。它按实际控制步区间选择，不按消息条数选择，也不等到容量用满才裁剪。

| 历史交互 | 第 20 步请求 | 第 30 步请求 |
| --- | --- | --- |
| 0–10 | 命中锚点 0，完整保留 | 命中锚点 0，完整保留 |
| 10–20 | 最新片段，完整保留 | 不命中锚点且不再最新，替换为 GAP `[10,20)` |
| 20–30 | 尚未发生 | 命中锚点 25，且为最新片段，完整保留一次 |

锚点 25 选择整个 20–30 片段，不要求新增第 25 步观测。下面列出两轮 `input` 的全部消息顺序；观测包含机器人状态、图片和 `OBSERVATION_END` 标记。

```text
第 20 步：
任务 → 相机标定
→ 观测 0（image-001.jpg）→ act 0–10 → 回执 0–10
→ 观测 10（image-002.jpg）→ act 10–20 → 回执 10–20
→ 当前观测 20（image-003.jpg）

第 30 步：
任务 → 相机标定
→ 观测 0（image-001.jpg）→ act 0–10 → 回执 0–10
→ 观测 10（image-002.jpg）→ GAP [10,20)
→ 观测 20（image-003.jpg）→ act 20–30 → 回执 20–30
→ 当前观测 30（image-004.jpg）
```

### 省略区间与摘要（GAP）

第 10、20 步的边界观测均保留。10–20 内原本没有额外的中间观测，所以本次省略的是这一段的完整动作数组和工具回执。每个 `act` 有 10 行、每行 14 个数：`[左臂 dx,dy,dz,rx,ry,rz,夹爪,右臂 dx,dy,dz,rx,ry,rz,夹爪]`；位移单位为米，旋转为世界坐标系下的旋转向量增量（弧度），夹爪为 0–1 开度目标。

<details>
<summary>展开 10–20 步被省略的完整动作调用与回执</summary>

```json
[
  {
    "type": "function_call",
    "name": "act",
    "call_id": "act-529a4225541d421e9414d74795f6bca9",
    "arguments": {
      "actions": [
        [0, 0.005, 0, -0.04, 0.04, -0.04, 1, 0, 0, 0, 0, 0, 0, 1],
        [0, 0.005, 0, -0.04, 0.04, -0.04, 1, 0, 0, 0, 0, 0, 0, 1],
        [0, 0.005, 0, -0.04, 0.04, -0.04, 1, 0, 0, 0, 0, 0, 0, 1],
        [0, 0.005, 0, -0.04, 0.04, -0.04, 1, 0, 0, 0, 0, 0, 0, 1],
        [0, 0.005, 0, -0.04, 0.04, -0.04, 1, 0, 0, 0, 0, 0, 0, 1],
        [0, 0.005, 0, -0.04, 0.04, -0.04, 1, 0, 0, 0, 0, 0, 0, 1],
        [0, 0.005, 0, -0.04, 0.04, -0.04, 1, 0, 0, 0, 0, 0, 0, 1],
        [0, 0.005, 0, -0.04, 0.04, -0.04, 1, 0, 0, 0, 0, 0, 0, 1],
        [0, 0.005, 0, -0.04, 0.04, -0.04, 1, 0, 0, 0, 0, 0, 0, 1],
        [0, 0.005, 0, -0.04, 0.04, -0.04, 1, 0, 0, 0, 0, 0, 0, 1]
      ],
      "execution_note": "Advance the open left gripper toward the set square’s left end while continuing its downward orientation at the current EE height. Keep the right arm stationary; grasp clearance remains uncertain."
    }
  },
  {
    "type": "function_call_output",
    "call_id": "act-529a4225541d421e9414d74795f6bca9",
    "output": {
      "executed_step_interval": [10, 20],
      "predicted_steps": 10,
      "dispatched_steps": 10,
      "executed_steps": 10,
      "unexecuted_steps": 0,
      "executed_prediction_indices_inclusive": [0, 9],
      "executed_command_ledger_sha256": "820db6cef74bfacbaed17b6279f7e8f0e10363c5d4c26e3c00704267469d2b89",
      "last_submitted_command": {
        "left_ee_pose": [-0.28476595878601074, -0.2726849317550659, 0.9412476420402527, 0.8053427338600159, -3.920740709872916e-06, 0.5184870362281799, 0.28739234805107117],
        "left_ee_joint_state": [1.0],
        "right_ee_pose": [0.30044272541999817, -0.35229969024658203, 0.9214999675750732, 0.706893265247345, -1.4518835200760805e-07, 1.0947035633535052e-07, 0.7073202133178711],
        "right_ee_joint_state": [1.0]
      },
      "latest_tracking": {
        "left": {
          "position_error_m": 0.000624797131204351,
          "orientation_error_rad": 0.010173359155984038
        },
        "right": {
          "position_error_m": 2.819320175084436e-05,
          "orientation_error_rad": 0.0003013499951376096
        }
      },
      "controller_events": [],
      "sampled_steps": [20],
      "terminal": false,
      "success": "not supplied to policy; infer progress from RGB only"
    }
  }
]
```

</details>

第 30 步实际发送的 GAP 以 `<TRAJECTORY_GAP>` 包裹以下内容：

```json
{
  "source": "LIVE",
  "reason": "compressed_history",
  "omitted_action_interval": [10, 20],
  "interval_convention": "[start,end)",
  "notice": "Intermediate actions and observations are not shown. Do not infer continuity or task success across this gap.",
  "summary": {
    "chunks": [
      {
        "action_interval": [10, 20],
        "execution": {
          "executed_steps": 10,
          "predicted_steps": 10,
          "discarded_prediction_steps": 0,
          "execution_note": "Advance the open left gripper toward the set square’s left end while continuing its downward orientation at the current EE height. Keep the right arm stationary; grasp clearance remains uncertain.",
          "controller_interrupted": false
        }
      }
    ]
  },
  "summary_scope": "Reported action intent or execution metadata; not verified visual outcome or task success."
}
```

GAP 保留已执行步数、预测/丢弃步数、意图和中断摘要，不保留完整动作数组、控制目标、跟踪误差和完整回执。意图摘要不能证明抓取或任务成功；原始交互仍在本地记忆和运行存档中。

[完整案例](../../docs/examples/memory-anchor-20261102/README.md) 展开两轮的全部请求、机器人状态、相机标定、所有动作与回执、实际 Codex 提示和模型输出。图片只以文件名表示，没有图片附件或内嵌图片数据。

## 上下文与模型接口

正常工具交互按“观测 → `function_call` → `function_call_output` → 后续观测”排列。调用包含动作请求，回执说明实际执行情况；`role/content` 是消息包装，不等于一个动作。

| RoboDojo ICL 请求部分 | 内容 |
| --- | --- |
| `instructions` | 任务规则、动作格式和执行约定 |
| `tools` | `act` 的参数 schema |
| `input` | 固定前缀（任务、按配置加入的标定与示范）＋选中历史或 GAP＋当前观测＋尚未提交的反馈尾部 |

本案例没有示范。时间采样不修改固定前缀；相同边界观测去重，同一步内容变化的观测仍保留。零步事件随选中的后续片段输出，当前末尾的零步反馈也会保留。

Codex provider 将结构化请求转换为提示文本和图片附件，模型返回动作 JSON，再由适配器封装为工具调用。通用 Agent 使用 `prompt / images / schema` 组织当前观测、选中历史、反馈、触发原因与能力；内部单元相同，不要求所有 API 都呈现为 `function_call` 消息。完整历史记忆保留全部已捕获交互，不代表每个仿真帧都发送为图片，图像采样另行配置。

## 持久化与跨任务记忆

运行时使用进程内记忆，不会每轮读取之前的请求文件或 `run.json`。`reset()` 清空当前 episode，进程重启后的自动恢复尚未实现。

跨任务经验可从 `global/`、`tasks/<task-key>/`、`task_classes/<class-key>/` 显式导入和检索；任务/任务类文档需声明 `scope` 与 `scope_key`。当前是词项匹配，不是向量检索；跨任务经验自动提炼与跨层晋升尚未完成。经验库已有显式发布、冲突归档和证据置信度累积规则，默认存储在源码外的 `data/memory/`，新库为空，见[经验与提示边界](../../docs/experience-boundary.md)。经验和示范需由调用方交给 context，不自动加入所有 Agent。

## 模块分工

| 位置 | 职责 |
| --- | --- |
| [definition](definition) | 单元、事件、观测引用和协议定义 |
| [memory_in](ingestion) / [protocols](protocols) | 输入转换和校验 |
| [management](storage) | 单元、观测和经验库存储 |
| [memory_out](selection) | 历史选择、经验检索和输出视图 |
| [context](context/README.md) | 模型输入组装 |
| [RoboDojo 示范接入](../integrations/benchmarks/references/robodojo) | 外部示范文件读取和 benchmark 专属格式转换 |

## 跨轮经验与探索

当前轨迹仍用 MemoryUnit。新增文件经验库将 `global / task-family / task-specific` 映射为全局、任务类和任务作用域；Agent 按需读取索引和叶文档。评测只读，探索写本轮 inbox，外层流程依据真实评分提炼并发布经验，成功轨迹才发布配方。

文件协议、发布规则、启动配置和冻结计划的完整说明见 [记忆驱动的规划与探索](../../docs/memory-guided-exploration.md)。`recent` 保留最近若干完整工具交互；它与 `anchored` 的物理时间采样不同，也不是模型原生消息压缩。

## 可转移代码与经验

`memory_in/skill_documents.py` 读取显式 workspace 的 SKILL.md，支持需求过滤和覆盖通用提示；`workspace.py` 只冻结新产生的 `skills/`、`lessons/` 文本，带内容哈希供新 Test 会话只读加载。它们不替换逐步交互记忆，也不随包提供学习好的知识。见 [EMERGE / EmbodiedEvo](../../docs/emerge-embodied-evo.md)。

当前任务的显式计划状态由 `orchestration/planning/state.py` 管理，与跨任务知识分开。多场景知识支持 `experience_corpus` 和 `skills_lessons` 两种内容协议，共享生产、冻结、只读测试的生命周期；使用见[研究流程](../../docs/research-workflows.md)。

## 工作知识与冻结快照

[WorkspaceKnowledge](knowledge/workspace.py) 管理 `skills/` 与 `lessons/` 文本，使用 `access="write"` 或 `access="read"`。写模式可修订工作文件并发布新快照；读模式加载并验证冻结内容，拒绝修改与发布。它不识别 Playground/Test 阶段；阶段到权限的映射属于方法层。快照继续使用 `workspace-session-v1` 协议。

技能文档的frontmatter元数据使用 `metadata: {"openrsi": {"requires": {"bins": ["python"]}}}`；旧项目名称的元数据键不再作为运行协议；遇到非规范元数据会明确报错，避免悄悄丢弃依赖检查。

## 方法扩展

上述 `AnchoredInteractionMemory`、`AnchoredTrajectoryMemory` 当前位于 `openrsi.methods.robo_icl.memory`；anchor 算法属于方法。库中的 `InteractionMemory`、`TrajectoryMemory` 默认使用完整历史，通过 `selection` 注入选择器。Agent 使用的选择器接口见 `definition/selection.py`；方法配置见 `../methods/README.md`。
