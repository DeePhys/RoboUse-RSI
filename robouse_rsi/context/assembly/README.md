# Context：构造模型输入

本模块把当前观测、历史交互、知识和工具说明组织为模型输入。模型历史选择器位于 [selection/model.py](../selection/model.py)，可编辑的工作上下文位于 [working.py](../working.py)。模型连接和请求协议由服务与接入层处理。

## 选择实现

| 实现 | 谁决定保留什么 | 行为 |
| --- | --- | --- |
| 普通 ContextBuilder | 预先配置的程序选择器 | 渲染已选择的历史、当前观测与工具契约 |
| `context/selection/model.py:ModelHistoryContextBuilder` | 独立模型调用 | 从给定候选交互中选择原始索引；不改写证据 |
| `context/working.py:WorkingContext` | 当前 Agent 或调用程序 | 编辑工作文档；未覆盖的交互继续进入下一轮输入 |

### 按交互协议选择入口

| 调用方 | 输入组装入口 | 送给模型或策略的内容 |
| --- | --- | --- |
| 结构化 Agent | [MemoryContext](builder.py)、[ModelHistoryContextBuilder](../selection/model.py) 或 [WorkingContext](../working.py) | 当前观测、历史、反馈和可调用能力，组成 `DecisionInput` |
| 动作策略 | [ContextStrategy](strategies.py) | 将选中的交互、轨迹消息和示范组成 `ModelContext` |
| 窗口监督 | [screening.py](screening.py)、[examples.py](examples.py) | 筛查与复核使用的观测、遥测和参考样例 |

## 输入和格式

```text
观测 + 已选历史 + 任务/角色指令 + 允许的工具
  → ContextBuilder
  → DecisionInput / GenerationInput
  → 服务适配器 → 实际模型请求
```

通用结构化生成使用 `GenerationInput(prompt, images, schema)`。动作对话保留有顺序的观测、工具调用、回执和 GAP；代码控制保留提交的代码、标准输出、异常及请求图片；原生 SDK 会话由供应商维护自己的消息历史。共享记忆单元不要求所有模型使用同一种 wire 格式。

系统指令和工具契约来自配置及实际注册接口；方法 Prompt 位于 `methods/<name>/prompts/`。修改历史选择与改变历史的展示格式属于两个独立步骤。图片顺序、观测来源和执行区间必须在转换后可追溯。

## 由模型选择历史

```bash
python -m robouse_rsi methods run --config "${ROBOUSE_RSI_ASSETS}/robouse_rsi/methods/examples/context_model_selection.yaml" --dry-run
```

该示例先保留完整候选历史，再让独立模型选择索引。模型不能找回已被上游 recent/anchor 过滤的记录，也不能更改原始交互。每次选择增加模型调用与成本，运行记录会保存选择和实际输入。

## 由 Agent 编辑工作上下文

同一个 Agent 可以通过工具同时规划、整理上下文和写知识。`WorkingContext` 提供工作文档，`ToolMemory` 保留完整交互，两者分开存储。

| 工具 | 行为 |
| --- | --- |
| `context.read()` | 读取正文、episode、版本、已覆盖索引和字符预算 |
| `context.replace(content, episode_id, expected_revision, through)` | 原子替换工作正文，声明已处理档案前缀 `[0, through)` |
| `memory.read(start=0, limit=10, include_trace=false)` | 按原始索引读回交互及前后观测 |
| `memory.inspect(call_id)` | 查看一次工具调用的详细 trace |
| `knowledge.write(path, content)` | 在允许写入的知识库保存 Skill/Lesson |

例如，已有 12 条交互时提交 `through=12`，下一轮使用新正文和第 12 条之后的新交互。早期原始记录仍可读回。工作正文标为调用者撰写，不能覆盖系统规则、当前观测、工具权限或真实评分。

版本、episode、索引或长度校验失败时，正文保持原样。episode reset 同时清空工作文档。`max_chars` 只限制文档字符数；尚未整理的交互仍可能增长，编辑也消耗工具与决策预算。

```bash
python -m robouse_rsi methods run --config "${ROBOUSE_RSI_ASSETS}/robouse_rsi/methods/examples/context_agent_managed.yaml" --dry-run
```

真实运行前配置环境与模型服务，并在 `allowed_tools` 中开放需要的工具。WorkingContext 使用 full 档案，不能同时启用其他历史截断；它和独立的模型历史选择构造器 是不同构造器，不叠加。程序 Agent 也可调用这些接口；需要统一审计记录时使用工具调用路径。

## 图像与公开请求

`observation_images.py`、`camera_prompt.py` 处理相机与标定呈现；`image_budget.py`、`image_window.py` 处理图像预算；`reference_messages.py` 组织动作对话与 GAP。`cache.py` 只描述稳定前缀边界，供应商字段由接入层在请求副本中生成。

`screening.py`、`diagnosis.py`、`posthoc.py` 为风险、诊断和事后评审组织证据；相应判断由 Evaluation 完成。图片编码复用 `utils/image/`，上下文不读取仿真特权真值。

## 使用范围

自定义 ContextBuilder、ModelHistoryContextBuilder 和 WorkingContext 接入通用结构化 Agent。原生工具 SDK 会话、ICL、native cells 和窗口监督各自维护输入协议，不能直接附加这一构造器；应在相应方法接口中扩展。`--dry-run` 只检查装配，真实模型的选择或摘要质量需通过任务实验判断。

[方法配置](../../methods/README.md) · [Context 总览](../README.md) · [服务与角色](../../runtime/services/README.md) · [记录格式](../../runtime/RECORDING.md)
