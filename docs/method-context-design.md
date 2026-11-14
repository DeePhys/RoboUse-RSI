# 方法输入与记忆边界

依据当前八种预设的实际调用链整理。这里只描述 OpenRSI 已实现的行为，不以方法名称推断论文能力，也不把示例中的 prompt 或 memory 名称固化成枚举。

## 从代码得到的划分

执行层存在直接生成控制目标/动作块、生成并运行代码、调用已训练策略三种常见机制。它们可以组合：HarnessVLA 的决策器调用 VLA 和解析原语；PyRUA 的代码会话也能调用配置的 VLA；Spotter 监督独立执行的策略。方法不是互斥的三种类型。

模型输入应按实际使用位置管理：

- 角色指令：控制、感知、验证、筛查、经验提炼各有自己的指令。角色由实际配置或实现确定，不要求每种方法都填同一套角色。
- 运行时任务与观测：来自环境、任务卡、相机和状态，不应变成固定的 `instruction.md`。
- 工具与动作契约：来自已注册工具的 schema、API 签名、动作空间和限制。用户修改工具实现或配置时，描述须与其一致，不能靠复制一份静态 prompt 冒充接口变化。
- 历史与知识：先选择记录，再编码成当前决策器需要的形式。专家轨迹、在线历史、检索的经验文档有不同来源，不能混成一段无来源的文本。

system/user 是供应商消息角色；控制/验证/提炼是工作职责。两者不是同一分类。例：PyRUA 把执行契约、API、任务卡放在初始 user 消息；HexaShell 有单独 system 文档；EMERGE 的独立验证器不接收主 Agent 的全部历史。

## 八种方法的实际入口

| 方法 | 提示词或输入的修改入口 | 实际历史与输出形式 |
| --- | --- | --- |
| RoboProbe | `methods/robo_probe/prompts/*.md`；路径在 `settings.yaml` 的 `execution.prompt_files`；工具 schema 与动态观测仍由对应实现产生 | Chat 消息中的观测、目标调用、工具反馈；历史选择在 `memory.py`。图像窗口与整轮选择是两件事 |
| RoboICL | `methods/robo_icl/prompts/controller.md` 和 `memory.md`；`prompt_files` 选择文件，公共执行组件注入动作契约；专家前缀由 `policy.py.prepare_context()` 调用公共参考轨迹组件组装 | Responses 工具调用/执行回执；固定 TRAIN 前缀、LIVE 轨迹与 Gap。Anchor 策略在 `memory.py` |
| PyRUA-Lean | `methods/pyrua_lean/prompts/controller.md` 决定输入组织；公共 `execution/code/presentation/prompt.py` 提供执行契约、自动生成的 API、机器人知识和任务卡；方法的 `execution.instructions` 或 `instructions_file` 增加实验指令 | Chat 中的 Python 调用、文本结果和请求返回的图片；`_Transcript` 使用 `ConversationMemory` 留存类型化记录。执行器维护持久 Python 状态，不把它伪装成文本记忆 |
| HexaShell | `methods/hexa_shell/prompts/*.md`，顺序由 `settings.yaml` 中 `execution.system_prompt_files` 指定；任务、显式 skill/score 文件另行组装 | cells 对话、输出、图片窗口、可选供应商 reasoning。裁剪是请求视图；完整原始消息保留在 `Conversation.archive` |
| HarnessVLA | `methods/harness_vla/prompts/controller.md`；公共 `config/presets/tools/libero.yaml` 中真实原语的描述/schema，`execution.skills` 中 Skill 停止条件；经验提炼指令在公共提炼器 | 主 Agent 使用能力调用/结果和经验文档；VLA 接收其 `observation_format` 对应的图像/状态/指令，不接收整个聊天历史 |
| EMERGE | `methods/emerge_policy/prompts/` 下的控制、感知和验证文档 | 独立角色上下文；配置共享工作流维护计划、事实和恢复栈。可选历史整合要求完整输入，其他方法可省略它并保留自身记忆机制 |
| Spotter | `methods/spotter/prompts/{common,screen,judge,repair,verification}.md`，由 `verification.supervision.prompt_files` 指定 | 当前窗口、遥测、历史评审、触发原因、修复验证和可选样例。它们组装为评审请求，不应套用控制 Agent 的动作对话模板 |
| EmbodiedEVO | `methods/embodied_evo/prompts/controller.md`；代码和知识 API 由公共工具注册提供 | 工具交互中保留 Python 调用/反馈；Skills/Lessons 进入知识存储，有独立的发布、冻结与只读测试协议 |

PyRUA 的机器人知识文档目前仍在 `config/prompts/python_cells/`，API 文档由真实 Python 接口生成。此处保留公共来源，避免每复制一个方法就复制底层机器人说明。额外实验指令可以从方法配置加载。需要改变 cell 运行协议时必须修改/扩展执行组件，不能只修改提示词。

## 内部记录与外部格式

沿用 `MemoryUnit`：前后观测引用、类型化事件、Execution 和 Provenance。不同信息放在 `TypedContent.schema/data` 中；不添加一批要求所有方法填 null 的 code/VLA/图像专用字段。

当前使用的协议包括：

- `ToolCallProtocol`：Responses 风格调用和执行回执。
- `ChatMessageProtocol`：完整 Chat 消息。保留工具参数、返回文本、图片引用/内容与供应商扩展字段；无法编码的 schema 明确报错。
- `CapabilityProtocol`：结构化 Agent 的能力调用/结果；底层执行轨迹通过 trace ID 关联。
- `OpenRSIInteractionProtocol` / `StructuredContextProtocol`：环境交互及结构化上下文。
- `LayeredFileProtocol`：任务/全局经验文档。知识文档不是一条在线交互，仍由知识存储管理。

已训练模型的 observation adapter 是另一条输入边界，不把数值张量强行转成 Chat。图像窗口、角色隔离、知识冻结同样不是按序号抽样的替代名称。

Chat 记录的 `Execution(status="context", executed_steps=0)` 只说明这是上下文记录，不声称 cell 或机器人未执行。真实步数、动作、错误和产物仍来自执行记录/回执；解析文字不能补出执行事实。

## 修改保留规则

RoboProbe 默认保留全部交互。修改 `settings.yaml`：

```yaml
memory:
  factory: openrsi.methods.robo_probe.memory:HistorySelection
  settings:
    keep:
      - 0
      - 3
      - 7
    skip: []
    retain_latest: true
```

索引从 0 开始，指模型决策轮次：观测以及该轮完整的模型/工具交互（含修复）。固定 system/任务/专家前缀和正在进行的当前轮不参与删除。省略区间自动变成 `MEMORY_GAP`，调用及结果不会拆开；完整来源仍在 store 中。

`keep` 未设置或为 null 表示全部，`skip` 排除指定索引；`retain_latest` 保护最后一条可选记录。RoboProbe 的当前轮始终保留，不能用此开关删除。可在本方法 `memory.py` 重写 `select_indices(records)`，返回有序、不重复、合法的索引列表；传入的是各轮的类型化记录。

RoboICL 默认仍用 Anchor。要改用显式序号选择，可以把 memory 工厂设为 `openrsi.memory.selection.indices:IndexedTrajectoryView`，使用相同 keep/skip/retain_latest 设置。此时索引指已执行轨迹段，和 RoboProbe 的决策轮次不是同一时间单位。对应的 `TRAJECTORY_GAP` 使用真实动作步区间。零执行纠错与所属调用成组保留。

`SparseTrajectoryView` 承担通用轨迹 Gap 组装；`AnchoredTrajectoryView` 只负责方法特有的 anchor 决策。选择算法与消息编码不再捆在一起。

## 支持边界

未设置可选组件时采用运行器已有默认；配置继承中的 null 删除该覆盖项，不等于删除必需的系统契约。已配置的选择器/提示词必须实际生效，不支持的组件组合报错。

目前没有让所有运行器任意互换输出协议：Chat、Responses 和结构化能力请求有不同契约；原生供应商会话还可能管理自己的压缩和 reasoning 重放。已有构造接口支持输入/输出 protocol；新增格式必须提供真实适配器并接入对应运行器，不能只写一个不存在的 format 名称。

扩展已有字段的呈现，只扩展编码器；新增信息用新的 TypedContent schema 并实现采集/读取；只有缺失公共语义时才修改 MemoryUnit。未知 schema 不应被当成空值忽略。
