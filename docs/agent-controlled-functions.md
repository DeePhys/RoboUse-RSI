# 功能策略由程序或模型决定

本次审查依据五个功能职责，以及 Context Language Models 的启发：把功能所操作的状态和基础能力开放出来，让程序或模型决定怎么使用。保留现有目录、配置格式和参考方法默认行为，只补缺失的能力与调用接口。

CLM 将 live context 映射为可编辑文件，模型修改后会影响下一轮输入。OpenRSI 此次实现的是结构化 Agent 的可编辑工作上下文，通过工具读写文本；没有复制其 Bash 文件同步、模型训练或缓存复用系统。参考：[论文 §4.1](https://arxiv.org/html/2609.37725v1#S4.SS1)、[官方 harness](https://github.com/facebookresearch/context-language-models/blob/main/clm/clm_harness/README.md)。

## 分清基础操作和决策策略

| 功能 | 公共机制 | 可以由程序或模型决定的策略 |
| --- | --- | --- |
| Orchestration | 工具分发、计划状态、子任务预算、取消与恢复接口 | 如何拆任务、委托谁、什么时候重试 |
| Context | 原始记忆、可编辑工作文档、读取接口、版本和输入组装 | 保留、删除、重写、组织什么信息 |
| Execution | 动作接口、Python 会话、VLA/WAM 调用、控制预算和回执 | 选择动作、生成控制代码或调用已有策略 |
| Evaluation | 观测证据、检测接口、判断格式和实际任务评分 | 如何依据证据判断进展或失败 |
| Learning | 读取经历、生成候选知识、知识写入、版本和冻结 | 提炼什么 Skill/Lesson、如何修订、何时提交 |

模型生成代码，再由 Python 执行，策略仍然来自模型。程序负责文件读写，也不意味着上下文选择策略由程序决定。配置里的 `implementation` 描述该组件的实现，不足以单独判断整个功能由谁决策；还须看哪个控制器实际调用了操作。

一个主 Agent 可以同时计划、整理上下文、判断结果和更新知识，不需要为每个功能额外请求一个模型。需要专门角色时，可以使用独立模型调用或有界任务委托。

## 审查结果与调整

| 范围 | 现状 | 本次处理 |
| --- | --- | --- |
| 工作流与 Agent | 已可接程序 Agent、模型 Agent、计划工具和子任务委托 | 复用已有入口；不拆分单次决策 |
| Context | full/recent/anchor 是程序选择；ModelContext 是独立模型选择原始索引 | 新增 WorkingContext，允许当前 Agent 自己重写工作上下文 |
| Execution | 动作、代码、冻结策略已有不同执行协议 | 保留实现和预算；不把模型生成代码错误归为固定程序策略 |
| Evaluation | 程序检测、模型验证与并行监督已有入口 | 保留实际任务评分；编辑笔记不改变真实执行或成功标记 |
| Learning | 主 Agent 直接写知识、独立提炼器和监督脚本的总结路径并存 | 保留各自调用时机；接通原始经历读取与直接知识写入的共同示例，不强制增加 Learner 调用 |
| 配置与记录 | 已有组件装配、权限和统一交互记录 | 扩展允许工具和装配；用原有记录保存上下文修改与下一轮输入 |

学习相关位置保持明确：HarnessVLA 的可选提炼调用 `learning/`；EmbodiedEVO 的主 Agent 在生成 Skill/Lesson 后调用 `knowledge.write`；Spotter 监督实验的可选 LEARN 路径仍在 `orchestration/supervision/driver.sh`，没有因这次调整被默认启用。后者尚未迁移为独立学习器，但这不影响“模型在原有流程中承担 Learning”的功能解释。

## 可编辑工作上下文

新增 [WorkingContext](../openrsi/memory/context/working.py) 提供两个彼此独立的对象：

1. **完整交互档案**：ToolMemory 保存真实请求、执行反馈、观测和 trace。上下文编辑不删除或修改它。
2. **工作文档**：调用者维护的文本，可写摘要、计划、假设、TODO，也可清空或重新组织。它明确标注为 caller_authored，不能充当原始观测。

每轮输入包含工作文档、尚未被文档覆盖的交互，以及当前观测、最新工具反馈和工作流 trigger。系统提示词、任务观测、工具权限和真实结果均在可编辑文档之外。

| 接口 | 行为 |
| --- | --- |
| `context.read()` | 返回工作文本、episode_id、revision、through、available 和字符预算 |
| `context.replace(content, episode_id, expected_revision, through)` | 替换全文，并声明已经处理档案前缀 `[0, through)` |
| `memory.read(start=0, limit=10, include_trace=false)` | 按原始索引找回交互及前后观测；按需获取完整内部执行 trace |
| `memory.inspect(call_id)` | 使用已有接口读取一次调用的详细 trace |
| `knowledge.write(path, content)` | 使用已有知识工具保存提炼出的 Skill/Lesson |

例：模型看到 available=12，整理前 12 次交互后提交 through=12。之后的交互继续进入输入；前 12 次仍可用 memory.read 查回。through 可以保持原值或前进，不能凭空指向尚未存在的记录。模型可以彻底重写正文，不局限于筛选原始索引。

编辑校验 episode、版本、索引和长度；失败时不改变原文。记忆 reset 时工作文档一起重置。context 工具自身的完整内容仍进档案，但后续历史只显示操作回执，避免文档在读写之间反复嵌套。

`max_chars` 仅限制工作文档的字符数，不是模型总 token 预算。尚未整理的交互仍可能增长；编辑也消耗正常的决策/工具调用预算，不是免费操作。完整 trace 默认不进入上下文，避免每次把所有底层控制步重新送给模型。

## 配置与调用

可运行配置见 [context_agent_managed.yaml](../openrsi/methods/examples/context_agent_managed.yaml)。关键片段如下：

```yaml
components:
  controller:
    implementation: model
    protocol: tool_call
    agent:
      # 还需配置提示词、服务和任务工具。
      allowed_tools: [context.read, context.replace, memory.read, knowledge.read, knowledge.write]
  workspace:
    implementation: code
    protocol: direct
    context:
      factory: openrsi.memory.context.working:WorkingContext
      max_chars: 24000
roles:
  orchestration: controller
  context: [workspace, controller]
  learning: controller
```

workspace 实现基础操作，controller 决定如何整理和学习。底层存储设为 full；不能同时开启 recent/anchor 或计划工作流的历史截断，以免模型整理后的内容又被另一套规则隐式删除。独立 ModelContext 与 WorkingContext 是两种可选构造器，不叠加运行。

普通 Agent 装配和 example 的 Python 装配均自动注册工具，调用者仍须在 allowed_tools 中显式允许。程序 Agent 可以发起相同 ToolCall；现有程序可直接使用 WorkingContext 的接口。直接调用不会自动生成工具审计事件，需要完整调用记录时走工具路径。

运行检查：

```bash
python -m openrsi methods run --config openrsi/methods/examples/context_agent_managed.yaml --dry-run
```

## 边界与验证

本次接入通用 structured agent 后端。原生模型会话由供应商维护消息历史；它不支持在外层附加这一 ContextBuilder。ICL、native cells 和并行监督也继续使用自己的上下文适配器。八种参考方法均保持原默认设置，新示例单独展示组合方式。

验收覆盖：重写影响下一轮输入、原始观测与 trace 可找回、未覆盖的历史仍可见、错误编辑原子性、跨 episode 隔离、无文档递归膨胀、同一模型整理上下文并写知识、两种装配入口一致、上下文版本和实际输入写入原有记录。fixture 只验证接口和执行语义，不证明真实模型的管理策略更好。

这些测试也不证明具备完整 CLM 复现效果。后续效果实验应固定任务、模型、工具与预算，对比 full/recent、独立模型选择和主 Agent 自主管理，并统计任务结果、模型用量与编辑开销。
