# OpenRSI 抓剪刀监督与 ICL 对齐积木案例总结

本文总结 RoboDojo 中两种已实跑的闭环：**Pi0.5 执行抓剪刀任务，GPT 负责检测与局部干预；GPT 直接生成动作，完成 ICL 对齐积木任务。** 前者验证了实际干预链路，但任务未成功；后者在选定布局中获得原生满分。两者任务、控制方式和运行版本不同，不能用这两个结果直接比较方法优劣。

整理日期：2026 年 10 月 31 日。剪刀主案例采用最近五任务批次；ICL 主案例采用后来改为每轮 10 步的版本，同时保留早期 5 步版及 GAP 记录。

## 两个案例的核心区别

| 项目 | 抓剪刀监督案例 | ICL 对齐积木案例 |
| --- | --- | --- |
| 任务 | general_pickup，抬起薄荷绿色剪刀 10 cm | align_blocks，用三角尺把三个积木推齐并复位 |
| 普通动作由谁生成 | 本地 Pi0.5 | GPT |
| GPT 的职责 | 风险筛查、专家判断、局部修复、修复后复核 | 每一轮直接决定机器人动作 |
| 模型配置 | gpt-6-astra；筛查 medium，专家及复核 xhigh | gpt-6-astra，xhigh |
| 普通动作形式 | 双臂关节目标及夹爪目标 | 双臂末端位姿增量及夹爪目标 |
| 动作窗口 | 每窗口 10 步 | 每轮预测 10 步，最多执行 10 步 |
| 记忆使用 | 最近交互摘要和修复反馈，配合当前前后画面 | 保留的观测、动作调用、执行回执及可选 GAP 压缩 |
| 运行结果 | 200 步，score=0，success=false | 135 步，score=100，success=true |
| GPT 调用 | 16 次筛查、3 次专家判断、2 次复核 | 14 次动作决策 |

两条主案例均为 seed=0、layout=0，原生动作上限为 200。这里的“步”指一次环境控制动作，不是一次 GPT 调用、一个消息或一次渲染。两者的模型调用均经当时配置的 Codex 登录接口完成，不应记为直接使用付费 OpenAI API 的实验。

## 抓剪刀的监督与干预过程

任务指令为 `Pick up the mint green scissors by 10 cm.`。场景中有剪刀、笔、美工刀等杂物。Pi0.5 根据相机图像、机器人状态和任务指令输出动作，GPT 不参与每一个普通控制步。

<video controls playsinline preload="metadata" width="960">
  <source src="media/scissors-and-icl/scissors-three-cameras.mp4" type="video/mp4">
  当前预览器不支持内嵌视频，请使用下面的 MP4 链接。
</video>

[打开抓剪刀三视角视频](media/scissors-and-icl/scissors-three-cameras.mp4)。画面从左到右为左腕、头部、右腕；按记录帧每秒 2 帧慢放。

![抓剪刀第 104 步判断、第 109 步修复后和第 119 步复核的实际画面](media/scissors-and-icl/scissors-intervention.jpg)


```mermaid
flowchart TD
    A["相机图像、机器人状态、任务指令"] --> B["Pi0.5 生成 10 步关节动作"]
    B --> C["RoboDojo 执行并返回新观测"]
    C --> D["筛查前后画面与最近交互"]
    D --> E{"连续两次风险至少为 7"}
    E -->|否| A
    E -->|是| F["xhigh GPT 查看当前状态"]
    F --> G{"专家决定"}
    G -->|continue| A
    G -->|repair| H["执行有限的张爪、位移或旋转修复"]
    H --> I["记录执行反馈并重置策略预测"]
    I --> J["Pi0.5 再执行一个窗口"]
    J --> K["xhigh GPT 复核"]
    K -->|继续| A
    G -->|stop| L["结束当前轨迹"]
    K -->|停止| L
```

筛查在后台进行，策略最多提前执行一个窗口。因此，触发高风险的窗口与专家实际查看的当前步数可以不同。每条轨迹最多执行两次修复；专家也可以判断继续或停止，并非每次专家调用都会产生修复。

| 控制步或区间 | 实际发生的事件 |
| --- | --- |
| 30→40、40→50 | 筛查认为左手靠近紫白色笔而非剪刀，风险分别为 7、8 |
| 60 | 第一次专家判断为 repair：张开左夹爪，再上抬 5 cm |
| 60→64 | 张爪执行成功；上抬被 IK 拒绝，整套修复仅部分执行 |
| 64→74 | Pi0.5 接回控制；第 74 步复核认为仍选错目标，但允许继续 |
| 74→84、84→94 | 错误目标操作再次被检测，风险分别为 9、8 |
| 104 | 第二次专家读取上次失败反馈，将上抬幅度缩小为 2 cm |
| 104→109 | 张爪与上抬均执行成功；上抬实测约 1.68 cm，距目标剩余 3.2 mm，控制器返回 arrived |
| 109→119 | 策略重新执行 10 步；专家复核仍未确认任务进展，返回 continue |
| 149 | 又一次专家判断返回 continue，没有执行第三次修复 |
| 约 160 步后 | 筛查开始观察到右臂靠近正确剪刀 |
| 200 | 达到动作上限，原生判定未成功，得分 0 |

第二次专家实际返回的修复计划为：

```json
[
  {"op":"gripper","arm":"left","delta":[0,0,0],"gripper":"open"},
  {"op":"nudge","arm":"left","delta":[0,0,0.02],"gripper":"hold"}
]
```

**这个案例验证了“检测 → 专家 → 实际执行 → 交回策略 → 复核”。** 修复反馈影响了后续计划：5 cm 上抬失败后，专家改为 2 cm，并成功执行。但“局部动作执行成功”不等于“目标选择纠正”或“任务完成”。本条共执行 191 个策略动作和 9 个修复控制步，没有无干预对照，不能把较晚的正确目标接近归因于修复。

证据：[监督结果](../runs/supervised-robodojo/five-tasks-2026-10-30/general_pickup/trajectory/supervision/result.json)；[完整事件日志](../runs/supervised-robodojo/five-tasks-2026-10-30/general_pickup/trajectory/supervision/events.jsonl)；[第二次专家输入](../runs/supervised-robodojo/five-tasks-2026-10-30/general_pickup/trajectory/supervision/010-judge/prompt.txt)；[专家输出](../runs/supervised-robodojo/five-tasks-2026-10-30/general_pickup/trajectory/supervision/010-judge/output.json)；[干预后复核](../runs/supervised-robodojo/five-tasks-2026-10-30/general_pickup/trajectory/supervision/011-judge/output.json)。

## ICL 对齐积木的执行过程

任务要求使用三角尺推动三个积木排成一条直线，机器人回到初始位姿，并满足全过程不抬起积木的约束。GPT 负责整个任务的动作决策，不调用 Pi0.5，也没有独立的低风险策略与异常接管模式。

<video controls playsinline preload="metadata" width="960">
  <source src="media/scissors-and-icl/icl-three-cameras.mp4" type="video/mp4">
  当前预览器不支持内嵌视频，请使用下面的 MP4 链接。
</video>

[打开 ICL 对齐积木三视角视频](media/scissors-and-icl/icl-three-cameras.mp4)。画面从左到右为左腕、头部、右腕；相对保存视频慢放 4 倍。

![ICL 对齐积木从初始状态到第 135 步成功的关键帧](media/scissors-and-icl/icl-keyframes.jpg)


```mermaid
flowchart TD
    A["RGB、任务指令、机器人状态"] --> B["组装当前观测和保留的历史交互"]
    B --> C["xhigh GPT 输出动作数组与意图说明"]
    C --> D["检查格式、幅度和 IK 连续性"]
    D --> E["末端增量转成机器人控制动作"]
    E --> F["RoboDojo 执行最多 10 步"]
    F --> G["返回实际执行数量、回执和新观测"]
    G --> H["写入历史交互并选择下一轮上下文"]
    H --> B
    F --> I{"原生环境是否结束"}
    I -->|是| J["保存原生评分和录像"]
```

这次配置为 **zero-shot**：没有提供离线示范轨迹。这里沿用“ICL 调用逻辑”的称呼，实际利用的是当前轨迹的上下文反馈与历史交互，不能据此宣称验证了示范驱动的 few-shot 增益，也没有在线训练模型权重。

GPT 每次返回 `actions` 和 `execution_note`。每一行动作有 14 个数字：

```text
[left_dx, left_dy, left_dz, left_rx, left_ry, left_rz, left_gripper,
 right_dx, right_dy, right_dz, right_rx, right_ry, right_rz, right_gripper]
```

平移单位为米，旋转为世界坐标轴上的旋转向量增量，单位为弧度；夹爪目标 0 表示关闭、1 表示打开。例如第 8 轮的一行动作为：

```json
[-0.0006,0.0035,0,0,0,0,0,0,0,0,0,0,0,1]
```

其意图是左夹爪保持闭合，末端沿世界坐标小幅平移，右臂保持不动且夹爪打开；这是一条待执行命令，不是已经完成移动的证明。控制器把末端目标转换成关节控制，并检查连续性。每步平移范数上限为 3 cm，旋转上限为 0.15 rad；超限或求解拒绝需按执行回执处理。本条记录的 IK 拒绝次数为 0。

从实际动作意图记录看，过程包括：接近并调整三角尺抓取姿态，闭合夹爪，进行水平推动，判断积木已基本对齐，松开三角尺，然后逐步撤回并复位。原生环境最终在 **135 步**判定成功，得分 **100**。共 14 次 GPT 决策；最后一轮只执行到环境终止，因此不是 140 个控制步。动作意图用于解释规划过程，成功结论来自环境评分。

证据：[服务调用审计](../runs/services-robodojo/20261030_114148_xhigh_h10/service-audit.json)；[原生结果](../runs/services-robodojo/20261030_114148_xhigh_h10/20261030_114149_112039_align_blocks_0shot_s0_standard_l0_reasoning-xhigh_outdefault_pred10_exec10_livek25_taskdoc-robodojo-public-2026-09-23/result.json)；[第 8 轮实际动作](../runs/services-robodojo/20261030_114148_xhigh_h10/20261030_114149_112039_align_blocks_0shot_s0_standard_l0_reasoning-xhigh_outdefault_pred10_exec10_livek25_taskdoc-robodojo-public-2026-09-23/astra/codex/request-0008-34b30fc9/action.json)；[第 12 轮实际输入](../runs/services-robodojo/20261030_114148_xhigh_h10/20261030_114149_112039_align_blocks_0shot_s0_standard_l0_reasoning-xhigh_outdefault_pred10_exec10_livek25_taskdoc-robodojo-public-2026-09-23/astra/codex/request-0012-7a1742f8/prompt.txt)。

**运行版本需要区分：** 这条历史轨迹已接入 OpenRSI 的 ServiceRuntime 和记忆策略，但审计中仍明确记载 `rollout_owner: pinned RoboICL`。它是迁移阶段的真实成功记录，不能改写为后来已清理第三方方法调用的纯 OpenRSI 版本又完成了一次相同验证。实验也明确标注不是论文官方结果复现。

## ICL 的具体输入形式

### 每轮模型实际接收什么

这里的 ICL 是把已有交互作为上下文再次提供给模型，让它根据执行反馈生成下一批动作。一次请求可分成以下内容：

| 内容 | 本次实验的具体形式 | 是否随轨迹变化 |
| --- | --- | --- |
| 行为与接口说明 | `instructions`：机器人、动作空间、坐标系、步长限制、输出要求，以及如何理解 GAP | 单次运行中基本固定 |
| 任务背景 | `input` 开头的任务指令、公开任务规则、初始头部相机标定 | 任务和初始场景确定后基本固定 |
| 离线示范 | 其他轨迹的观测、动作和反馈，可用于 few-shot | 本文两条 ICL 轨迹均为 0-shot，没有这部分 |
| 当前轨迹历史 | 先前观测、动作调用、执行回执，部分区间可能换成 GAP 摘要 | 每轮增长，再按规则选择 |
| 当前观测 | 当前控制步数、双臂关节状态、末端位姿、夹爪状态及三视角图像 | 每轮更新 |

实际 `prompt.txt` 在开头说明之后保存一个包含 `instructions` 和 `input` 的 JSON 对象。下面是结构示意，省略具体数值；不是可以直接执行的完整请求：

```text
instructions: 机器人与动作接口规则
input:
  user: 任务指令与公开评分规则
  user: 初始头部相机标定
  user: 第 0 步机器人状态 + 图像附件
  function_call: act，提出一批动作
  function_call_output: 这一批动作的实际执行回执
  user: 执行后的机器人状态 + 图像附件
  ...保留的历史或 GAP...
  user: 当前机器人状态 + 图像附件
```

**文本文件不是全部视觉输入。** 此次 Codex 适配器把历史消息序列化为文本，把图片按顺序作为附件交给模型。文件中的 `image_attachment` 和 `attachment_index` 用于对应图片；只复制 `prompt.txt` 的文字，不等于提供了同样的视觉上下文。模型看的是相机画面和公开机器人状态，没有向策略提供隐藏物体真值位姿或在线成功标签。公开任务评分规则告诉它“什么算成功”，与直接告诉它“现在已经成功”不同。

这也解释了为什么每次重新启动一个临时 Codex 请求仍能延续任务：程序把需要保留的历史重新放进本轮输入。运行记录不能证明模型自动继承了上一轮会话，也不能把未回放的内部推理当成显式记忆。

### 消息、动作批次和控制步的区别

| 看到的字段或对象 | 含义 | 与机器人动作的关系 |
| --- | --- | --- |
| `role` / `content` | 消息的来源标记与内容容器；运行程序可以用 `user` 消息传入观测 | 一条消息不等于一个动作，也不表示真人刚说了一句话 |
| `function_call`，`name: act` | 模型提出的动作调用；`arguments` 中有 `actions` 和 `execution_note` | 一次调用可以包含 5 或 10 行控制动作 |
| `actions` 中的一行 | 双臂末端增量和夹爪目标，共 14 个数字 | 对应一个待执行控制步，是否实际执行要看回执 |
| `function_call_output` | 控制器/环境执行后由程序整理的反馈 | 与调用共享 `call_id`，不是模型自己声称动作成功 |
| 下一条观测消息 | 实际执行后的机器人状态和图像 | 用来检查动作效果，而不是继续描述动作意图 |

在本文的 Codex 运行方式中，模型返回结构化动作 JSON，适配器将它组织成 `function_call` 形式的历史。看到这个字段，不代表 Codex 在该轮直接通过原生 API 工具调用执行了机械臂；真正的执行由运行程序和控制器完成。

例如早期 5 步版第 12 轮输入中，45→50 这段完整历史的调用包含 5 行 14 维动作。第一行是：

```json
[0,0.005,0,0,0,-0.0165,0,0,0,0,0,0,0,1]
```

对应执行回执摘录如下。这里保留原值、删去部分字段；末端跟踪误差说明“下发了目标”与“物理状态精确到达目标”也不是一回事：

```json
{
  "executed_step_interval": [
    45,
    50
  ],
  "predicted_steps": 5,
  "dispatched_steps": 5,
  "executed_steps": 5,
  "unexecuted_steps": 0,
  "latest_tracking": {
    "left": {
      "position_error_m": 0.000637762228975488,
      "orientation_error_rad": 0.0027041013729391873
    },
    "right": {
      "position_error_m": 2.8163320803485906e-05,
      "orientation_error_rad": 0.00030151931893654307
    }
  },
  "controller_events": [],
  "terminal": false,
  "success": "not supplied to policy; infer progress from RGB only"
}
```

该回执的 `success` 明确说明没有向策略提供成功标签。文档中的最终 score=100 来自单独保存的环境评测结果；模型的动作意图、控制器执行成功和任务原生成功是三个不同层面的信息。

## 两种流程如何使用记忆

### 基本记忆单元与输出协议

两种流程都需要把“看到什么、提出什么动作、实际执行了多少、执行后看到什么”关联起来。按当前 OpenRSI 的通用设计，一个 `MemoryUnit` 表示一次交互，而不是一条 `role/content` 消息，也不要求只包含一个控制步：

```text
MemoryUnit
  id / episode_id                 本条记录及所属轨迹
  observation_before              执行前观测引用
  events                          动作提议、执行反馈、附加注释
  execution                       实际步数、预测步数、中断情况、动作意图等
  observation_after               执行后观测引用
  provenance / schema_version     来源协议与版本
```

图像和状态作为观测资源与引用关联。`events` 中的动作与反馈使用带类型的数据保存，内部基本单元不绑定某个模型 API 的消息格式。对外需要 `function_call` 历史时，由协议编码成该形式；监督器需要简短摘要时，可以导出不同视图。

当前代码的职责划分如下。这是现在的架构说明，不能倒推早期历史实验已经使用了全部相同实现。

| 层 | 责任 | 对应实现 |
| --- | --- | --- |
| memory definition | 定义稳定的记忆单元、事件、执行信息、观测引用 | [definition/unit.py](../openrsi/components/memory/definition/unit.py) |
| memory in | 根据输入协议把外部交互转换为内部单元，检查并准备写入 | [memory_in/interaction.py](../openrsi/components/memory/memory_in/interaction.py) |
| memory management | 保存单元与观测资源，维护轨迹顺序及记录一致性 | [management/units.py](../openrsi/components/memory/management/units.py) |
| memory out | 选择完整历史或 anchor 视图，再编码为调用方需要的上下文 | [memory_out/trajectory.py](../openrsi/components/memory/memory_out/trajectory.py)、[memory_out/units.py](../openrsi/components/memory/memory_out/units.py) |
| 转换协议 | 定义外部交互/消息与内部数据之间如何对应 | [protocols/interaction.py](../openrsi/components/memory/protocols/interaction.py)、[protocols/tool_calls.py](../openrsi/components/memory/protocols/tool_calls.py) |

调用关系可概括为：

```text
执行得到：前观测 + 动作提议 + 执行回执 + 后观测
  → memory in 按协议转换
  → management 保存 MemoryUnit 与观测资源
  → memory out 选择上下文并按输出协议编码
  → 与任务规则、当前观测一起交给下一轮模型
```

默认 `InteractionMemory` / `TrajectoryMemory` 使用完整历史；显式选择 anchored 变体后才使用锚点采样和 GAP。基础 ICL、历史选择策略、模型消息协议是可分开的配置，不需要为历史实验的方法名称再设一个专用入口。

### 剪刀监督与 ICL 分别读了什么

| 记忆内容 | 剪刀监督案例 | ICL 案例 |
| --- | --- | --- |
| 交互单元 | 策略窗口或一次修复，关联前后观测与回执 | 一批动作对应的观测、调用、执行回执和结果观测 |
| 典型使用方式 | 最近 6 条交互摘要，配合筛查窗口画面或专家当前画面 | 选择后的历史交互，供每一轮 GPT 动作决策使用 |
| 实际作用 | 专家根据上次 IK 失败改用更小上抬幅度 | GPT 结合此前动作与新观测，继续推动、松爪和复位 |
| 与任务成功的关系 | 修复成功后仍需复核策略是否恢复进展 | 完整动作回执也不能代替新画面和环境最终评分 |

剪刀流程中的记忆不只是“以前的图片”，还包括失败反馈。第 104 步专家知道上一次 5 cm 上抬被 IK 拒绝，因此改为 2 cm。ICL 中的记忆也不只是动作意图：回执记录真正执行了多少，新观测提供执行后的状态。若只保留 `execution_note`，就会丢失这两类证据。

### GAP 为什么出现在某些区间

**GAP 表示本轮上下文省略了某段详细历史，不表示仿真跳过这些控制步。** anchor 策略按预先配置的锚点选择历史块，同时可以保留最近一块；未选中的区间导出为 GAP。它不是等到“记满了 25 条”才统一截断，也不是每逢第 5 步就插入一个标记。具体保留结果取决于锚点设置、动作批次边界与当前最新位置。

早期每轮 5 步的第 12 轮输入中，实际有三个 GAP：`[10,15)`、`[25,30)`、`[40,45)`。这里的半开区间表示从第 40 步观测到第 45 步观测之间执行的 5 个动作，不把第 45 步之后的动作算进去。

你当时指出“有 GAP 和没 GAP 都隔 5 步”，这个观察是对的。区别在于这 5 步之间展示了多少执行细节。实际输入末段如下：

```text
第 12 轮请求，当前处于控制步 55：
  观测 40：机器人状态 + 图像
  GAP [40,45)：执行数量和意图摘要
  观测 45：机器人状态 + 图像
  function_call：45→50 的 5 行具体动作
  function_call_output：45→50 的完整执行回执
  观测 50：机器人状态 + 图像
  function_call：50→55 的 5 行具体动作
  function_call_output：50→55 的完整执行回执
  观测 55：机器人状态 + 图像
  → 模型据此生成第 12 轮新动作
```

**在这处实际记录中，40 和 45 两端的观测都保留了。** 相比 45→50 的正常块，40→45 少了完整 `function_call` 中的动作数组，以及完整 `function_call_output` 中的下发命令、跟踪误差、命令账本校验值等。留下的是下面这段实际 GAP 内容，已将原始单行 JSON 格式化：

```text
<TRAJECTORY_GAP>
{
  "source": "LIVE",
  "reason": "compressed_history",
  "omitted_action_interval": [
    40,
    45
  ],
  "interval_convention": "[start,end)",
  "notice": "Intermediate actions and observations are not shown. Do not infer continuity or task success across this gap.",
  "summary": {
    "chunks": [
      {
        "action_interval": [
          40,
          45
        ],
        "execution": {
          "executed_steps": 5,
          "predicted_steps": 5,
          "discarded_prediction_steps": 0,
          "execution_note": "With the left gripper closed, gently rotate the set square toward a horizontal pushing edge while maintaining height. Keep the right arm stationary; retention remains unconfirmed.",
          "controller_interrupted": false
        }
      }
    ]
  },
  "summary_scope": "Reported action intent or execution metadata; not verified visual outcome or task success."
}
</TRAJECTORY_GAP>
```

因此，这一处压缩的直接收益是省去详细动作和回执文本，并未省去两端图片，也没有改变控制步间距。若连续省略多个历史块，还可能省去内部观测；不能把这种一般情形说成这一个 40→45 GAP 已经删除了端点图片。摘要中的 `execution_note` 仍是报告的意图，不能证明已经抓住三角尺或完成对齐。

### 第 10 轮与第 12 轮为什么不同

同一段历史在不同轮次可以有不同展示方式：

| 早期 5 步版本 | 第 10 轮输入 | 第 12 轮输入 |
| --- | --- | --- |
| 当前控制步 | 45 | 55 |
| 已完成动作批次 | 9 批 | 11 批 |
| 实际 GAP | 10→15、25→30 | 10→15、25→30、40→45 |
| 40→45 如何展示 | 完整动作调用 + 完整执行回执 | GAP 摘要 |
| 最近一块完整历史 | 40→45 | 50→55 |

第 10 轮时，40→45 是最新完成的一块，可以因“保留最近一块”的规则完整进入上下文。到了第 12 轮，最新位置已经前移；40→45 未被固定锚点保留，于是显示为 GAP。变化发生在**生成下一轮输入的历史选择阶段**，不是重新执行或修改过去的动作。

本次文档主案例采用后来每轮 10 步的另一条轨迹，其第 10 和第 12 轮输入没有实际 GAP 历史块，只有 instructions 对 GAP 语义的说明。配置写了 anchored，或者搜索输入找到了 GAP 这个词，都不足以证明某轮实际压缩了历史。

早期 5 步版的结果为 **117 步、24 次决策、原生得分 100、IK 拒绝 0 次**。它与 10 步版是两条独立轨迹，不能合并计数。[早期版本汇总](../runs/roboicl-codex/20261029_195304_xhigh/summary.json)；[早期第 10 轮输入](../runs/roboicl-codex/20261029_195304_xhigh/20261029_195304_242021_align_blocks_0shot_s0_standard_l0_reasoning-xhigh_outdefault_pred5_exec5_livek25_taskdoc-robodojo-public-2026-09-23/astra/codex/request-0010-6bab55f0/prompt.txt)；[早期第 12 轮输入](../runs/roboicl-codex/20261029_195304_xhigh/20261029_195304_242021_align_blocks_0shot_s0_standard_l0_reasoning-xhigh_outdefault_pred5_exec5_livek25_taskdoc-robodojo-public-2026-09-23/astra/codex/request-0012-078ec3bf/prompt.txt)。

### 记忆保存在哪里，是否每轮读取之前的文件

这里要区分三个对象：**运行中的记忆、送进模型的上下文、磁盘上的实验记录。** 当前 `MemoryStore` 在进程内用列表保存记忆单元、用映射保存观测资源；完整存储与本轮选择出来的上下文视图分开。anchor 导出 GAP，不等于删除存储里的原始单元。

剪刀流程从运行中的 `InteractionMemory` 取上下文，结束时再导出 `memory.json`。历史 ICL 流程同样由运行中的轨迹历史组织下一轮请求；每个临时模型调用收到的是本轮显式传入的历史，并非自行扫描先前的 `prompt.txt` 或 `result.json`。图像附件可以从磁盘文件加载，这属于读取观测资源，不等于从日志文件重建所有对话记忆。

| 文件 | 用途 | 是否等于模型的记忆 |
| --- | --- | --- |
| `run.json` | 记录任务、seed、布局、模型、启动参数和环境版本等运行信息 | 否，是实验配置与来源记录 |
| `harness.json` | 保存动作步长、控制限制、相机、历史选择等本次生效配置 | 否，是执行与上下文组织规则 |
| 每轮 `prompt.txt` | 留存适配后的文本输入；图片另以附件提供 | 是当轮上下文的文本记录，不是全部原始存储 |
| `action.json` / 专家 `output.json` | 保存模型提出的动作或判断 | 是提议记录，不是执行成功证明 |
| `events.jsonl`、执行回执 | 保存实际运行事件、执行数量和错误等 | 可用于追溯，也可由程序选择部分内容送入上下文 |
| `memory.json`（剪刀案例） | 保存当时内部交互记忆的快照 | 是持久化记录；本实验不是每轮重读它来决策 |
| `result.json` | 保存轨迹结束后的评分、成功状态和统计 | 是实验结果，不是每轮直接反馈给策略的成功标签 |

配置规则在单次实验中基本固定，**记忆内容和本轮上下文则持续变化**。只保留配置文件无法恢复一条执行到一半的轨迹，还需要交互与观测数据；要真正继续执行，还要恢复仿真和控制状态。本次记录也不能据此宣称支持断点恢复、跨任务长期记忆学习，或自动把一次成功转化成下一次运行的示范。

## 可以得出的结论与下一步

剪刀案例说明，OpenRSI 已能在冻结的 VLA 策略外侧完成检测、专家调度、局部控制、策略重置和事后复核，并把执行失败反馈用于下一次计划。它也说明，仅让机械臂张爪、退开，未必能改变 VLA 对目标的持续误认。

ICL 案例说明，在选定的对齐积木布局中，GPT 可以结合视觉、机器人状态和历史交互，直接生成末端增量动作并完成任务。单条成功轨迹既不能代表所有任务的能力，也不能证明它优于 VLA 加监督；两条主案例的任务、动作空间、历史预算和运行代码版本并不相同。

后续最直接的改进是：专家同时看到触发高风险的原始窗口与当前状态；给筛查保留跨窗口进展摘要，识别重复空抓或持续无进展；把“修复执行成功”和“策略恢复有效进展”分开判断。验证改进时，应在同一任务、布局和预算下比较纯策略、策略加监督及 ICL，并补做当前纯 OpenRSI 路径的 ICL 实跑。

## 录像和原始文件

视频和关键帧已随本文保存在 `media/scissors-and-icl/`。原始日志、模型输入输出及参数通过相对路径指向项目的 `runs/` 目录；仅复制 `docs/` 时，视频仍可访问，原始记录链接需要同时保留对应实验目录。

- [抓剪刀三视角录像](media/scissors-and-icl/scissors-three-cameras.mp4)
- [抓剪刀干预前后关键帧](media/scissors-and-icl/scissors-intervention.jpg)
- [ICL 10 步版三视角录像](media/scissors-and-icl/icl-three-cameras.mp4)
- [ICL 10 步版关键帧](media/scissors-and-icl/icl-keyframes.jpg)
- [剪刀实验参数](../runs/supervised-robodojo/five-tasks-2026-10-30/general_pickup/run.json)
- [ICL 实验参数](../runs/services-robodojo/20261030_114148_xhigh_h10/20261030_114149_112039_align_blocks_0shot_s0_standard_l0_reasoning-xhigh_outdefault_pred10_exec10_livek25_taskdoc-robodojo-public-2026-09-23/run.json)
- [五任务完整报告](../runs/supervised-robodojo/five-tasks-2026-10-30/report.txt)

剪刀录像按记录帧每秒 2 帧慢放，ICL 录像为保存视频的 4 倍慢放；两者都不是模型调用的真实墙钟时间，不能直接按视频时长比较运行效率。更早的 114 步剪刀轨迹因专家主动停止而结束，属于另一条实验，本总结未把它的步数与最近这条 200 步轨迹混合。
