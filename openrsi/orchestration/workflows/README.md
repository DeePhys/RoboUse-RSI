# 流程方法

`orchestration/workflows` 实现可替换的通用流程算法：规定何时决策、执行、检测、干预、提炼经验和开始下一次尝试。流程用 Python 的循环、条件分支和状态变量表达；单项能力与其执行机制放在所属子系统，流程通过执行接口组合这些能力。

| 要改变什么 | 扩展位置 |
| --- | --- |
| 怎样检索记忆、识别失败、生成干预计划 | 对应子系统的算法 |
| 检测频率、升级条件、恢复顺序、经验提炼时机 | `methods` 的流程或局部规则 |
| 新的执行操作、并发能力、预算与记录机制 | `core` 定义接口，`runtime` 实现 |
| 模型 API、策略权重加载、benchmark 原生调用 | `integrations` |

## 流程如何运行

每个流程类提供 `context_kind`、可选的构造参数和 `run(context)`。构造参数保存流程设置；`run` 决定操作顺序。

```text
配置 method.name / method.settings
    → registry 创建 Workflow，检查 context_kind
    → Runtime 调用 workflow.run(self)
    → Workflow 调用 context 提供的操作
    → Runtime 校验、执行、记录并返回结果
    → Workflow 根据结果继续、切换分支或结束
```

**这里的 `context` 是 子系统运行器提供的执行接口，不是 LLM 的提示或历史消息。** 方法依赖 [core/workflows.py](../../core/workflows.py) 或 [core/exploration.py](../../core/exploration.py) 的协议，不导入 Runtime 实现，也不直接持有模型连接或仿真器。

## 当前文件与流程

| 文件 | 职责 | 执行上下文提供的主要操作 |
| --- | --- | --- |
| [workflows/campaign.py](campaign.py) | 跨场景尝试、知识冻结、独立测试 | `trial / freeze / finish` |
| [workflows/agent.py](agent.py) | 决策与工具执行交替进行 | `decide / execute / finish` |
| [workflows/episode.py](episode.py) | 动作提议、执行前后检测与干预 | `propose / check / intervene / execute / record` |
| [workflows/window_supervision.py](window_supervision.py) | 按窗口筛查、升级、修复与验证 | `window / start_screen / await_screen / expert` |
| [workflows/exploration.py](exploration.py) | 多次尝试、真实评分、经验提炼与发布 | `attempt / reflect / publish / finish` |
| [workflows/shell_commands.py](shell_commands.py) | 持续 shell 会话取命令、执行与结束 | `start / next_command / execute / finish` |
| [workflows/native_policy.py](native_policy.py) | 独立策略进程与主线程仿真交替运行 | `start / next_action / execute / finish` |
| [workflows/code_dialogue.py](code_dialogue.py) | 代码对话的询问、反馈、提醒与终止顺序 | `ask / remember / execute / nudge`，以及预算与终止状态 |
| [policies.py](../rules.py) | 局部流程规则，目前为连续风险确认 | `ConsecutiveRisk.update(verdict)` |
| [registry.py](../../orchestration/registry.py) | 内置方法注册、扩展包加载、上下文匹配检查 | `register / build` |

### Agent：决策—工具—反馈

`AgentWorkflow.run()` 的主体就是：

```python
while True:
    decision = context.decide()
    if isinstance(decision, AgentRunResult):
        return decision
    result = context.execute(decision)
    if result is not None:
        return result
```

`AgentRunResult` 来自 `core.workflows`。`decide()` 获取观测和记忆、调用 Agent，并检查取消、环境终止与决策预算；`execute()` 校验当前决定、执行工具并记录真实反馈。具体职责由对应子系统的执行上下文实现，方法负责让它们依次发生。

同一流程可以调用直接动作、运动原语和 `policy.run`，也可以调用配置的 `pi0_pick` 等技能。流程没有写死“先抓取、再搬运、最后释放”；工具选择由 Agent 根据现场和记忆决定。

例如 [LIBERO-PRO 成功轨迹](../../../docs/libero-pro-validation-20261102.md) 选择 `method.name: agent`：LLM 读取已有经验、定位物体、委托 Pi0.5 抓取，再调用原语搬运与释放。该次运行没有启用经验提炼外循环。

### Episode：执行前后检测

```text
提出动作 → 可选的执行前检测
    ├─ 无需干预 → 执行动作
    └─ 干预 → 终止 / 替换动作 / 请求重新规划
执行动作 → 可选的执行后检测 → 保存交互
    → 若环境结束则返回
    → 否则按检测结果终止或执行恢复动作 → 下一轮
```

`check_before`、`check_after` 控制检查时机。执行前的重规划回到循环开头，并受 Runtime 的重规划预算限制；执行后的恢复动作单独执行和记录。检测组件判断风险，干预组件生成响应，方法决定如何接续流程。

动作来源只需实现 `ActionPolicy.predict_actions()`，可以是 LLM 或 VLA。MonitorPipeline 的 off/passive/active 模式决定检测结果是否会触发干预。

### Window supervision：窗口监督与状态

| 状态或参数 | 用途 |
| --- | --- |
| `pending` | 保存一个尚未取回的异步筛查请求 |
| `gate` | 累积风险证据，决定是否调用专家 |
| `verification_due` | 标记修复后需要验证，由运行上下文维护 |
| `screen_every` | 每几个执行窗口启动一次普通筛查 |

每轮先执行一个窗口，再处理之前的筛查结果；随后优先处理修复后验证，否则按间隔启动普通筛查。有界异步模式下，筛查可与下一窗口执行重叠。若处理旧筛查时进行了修复，本轮修复前的快照不用于验证，验证等待修复后的新窗口。

`ConsecutiveRisk` 默认要求风险达到阈值并连续命中；低风险清空计数，触发升级后也清空计数。默认阈值为 7、连续次数为 2，窗口流程实际使用 Runtime 传入的值。它是流程升级规则，和 Pi0.5 等动作策略不是同一种 policy。

环境结束后，未取回的筛查只记录为 `terminal_screen`；如果修复后已经没有可执行的验证窗口，记录 `verification_unavailable`，不假称验证通过。

### Exploration：尝试与经验更新

正常情况下，默认顺序为：

```text
attempt：运行一次任务并取得真实评分
    → 可选 reflect：提炼经验
    → 可选 publish：发布经过验证的产物
    → 成功且 stop_on_success？结束：下一次尝试
```

参数为 `attempts / stop_on_success / reflect / publish`。成功尝试也先经过启用的提炼、发布步骤，再退出循环；循环在尝试前后检查取消。调用 `publish` 不代表所有草稿都能发布，产物验证与发布条件由 Runtime 和记忆组件执行。

`ExplorationRunner.attempt()` 装配内部 Agent 流程。外层决定何时再次尝试，内层决定该次任务中如何交替决策与执行。跨任务队列由新增 Campaign 上下文提供；迁移效果的自动对照评测仍未实现。

## 用配置选择方法

HexaShell 最新预设通过 `openrsi hexashell` 运行：外层 `native_policy` 协调仿真主线程与策略进程，内层 `robot_cells` 决定 LLM → Python cell → 工具反馈 → 图像裁剪的顺序。配置的 `cell_method` 可选择自定义流程；工具、模型服务与日志由 Runtime 装配。旧 Shell 方式通过 `--mode shell` 显式选择，其流程名为 `shell_commands`。见 [HexaShell](../../../docs/hexashell.md)。

PyRUA-Lean 提供 `pyrualean` 工作流与 `native_policy` 上下文：独立策略进程运行 OpenRSI 内的 Python cells、感知与运动学，仿真主线程按序执行它发出的原生关节动作。`start / next_action / execute / finish` 的顺序由 Workflow 决定，预算、去重、进程清理与评分由 Runtime 负责。通过 `openrsi pyrualean` 或 `serve robodojo --rollout pyrualean` 运行，不能混用 `agent` 或 `shell` 上下文。可通过 `policy` 配置开放 `robo.pi0_pick`，复用统一 VLA 服务与动作记录。见 [PyRUA-Lean](../../../docs/pyrualean.md)。

不同运行入口需要不同的执行上下文：

| 方法 | 配置入口 |
| --- | --- |
| `agent` | `openrsi agent --config ...` 文件中的 `method` |
| `exploration` | `openrsi explore --config ...` 的外层 `method`；内部 Agent 方法在 `run.method` |
| `window_supervision` | RoboDojo `serve robodojo --rollout supervised --reviewer-config ...` 的 reviewer 配置 |
| `episode` | Python 装配 `EpisodeRunner(..., workflow=...)`，包括 `from_services` |

例如，在完整 reviewer 配置中添加以下片段：

```yaml
method:
  name: window_supervision
  settings:
    screening: true
    screen_every: 2
    verify_repairs: true
```

`screen_every` 按窗口计数，窗口大小由 `window_chunks` 决定。配置片段本身不能独立启动实验，还需相应服务、角色和环境设置。`launch/*.yaml` 负责命令启动，方法配置放在目标命令读取的运行配置中。

`screening: false` 保留关闭监督的语义。若要跳过筛查而逐窗进入判定，再设置 `judge_without_screen: true`；修复后的窗口仍由 `verify_repairs` 控制验证。`screening: true` 与 `judge_without_screen: true` 不能同时使用。

RoboCasa/RoboTwin 的现有 `supervise` 成对实验驱动不接收这套 `window_supervision` 方法配置。工作流的上下文不匹配会报错，不能只替换 `method.name` 就获得另一套执行能力。

## 扩展流程

只改变局部升级条件时，可继承 `WindowSupervisionWorkflow` 并覆盖 `make_gate(context)`，返回提供 `update(verdict) -> bool` 的对象。例如改为“最近五次中三次高风险”，无需重写窗口执行和验证。

改变整体顺序时，实现自己的 `run(context)`。下面的方法只执行一次决策，继续复用工具校验、执行和记忆记录：

```python
from openrsi.core.workflows import AgentRunResult
from openrsi.orchestration.registry import builtin_methods


class OneDecision:
    context_kind = "agent"

    def run(self, context):
        decision = context.decide()
        if isinstance(decision, AgentRunResult):
            return decision
        result = context.execute(decision)
        return result if result is not None else context.finish("one_decision_complete")


registry = builtin_methods()
registry.register("one_decision", OneDecision)
workflow = registry.build({"name": "one_decision"}, context_kind="agent")
# 将 workflow 注入已装配的 AgentRunner，再调用 runner.run()。
```

`execute()` 只接受当前尚未执行的决定。方法不能绕过调用去重、真实步数校验、工具预算、取消或线程约束。

在方法的共享配置中，用 `components.workflow.factory` 指向 `openrsi.methods.my_method.workflow:Workflow`；底层原生配置仍使用 `method.name`。`python -m openrsi methods create my_method` 默认生成配置和说明；需要独有流程时再添加可选工作流，见 [可运行示例](../../methods/example/README.md)。加载器仍检查 `context_kind`；Agent 装配会在启动服务前检查验证和角色编排所需的接口。

若将方法发布为独立扩展包，可在扩展包的 `pyproject.toml` 注册：

```toml
[project.entry-points."openrsi.methods"]
one_decision = "my_rsi.workflows:OneDecision"
```

安装扩展包后设置 `method.name: one_decision`；`settings` 作为关键字参数传给工厂。只加载被选中的扩展入口。本地 `registry.register()` 只影响那个注册表实例，不会自动改变另一个 CLI 进程。

## 当前扩展边界

方法能够重组的粒度取决于执行接口。Agent 的 `execute()` 已经包含工具执行与记忆写入，不能只修改 Workflow 就把两者任意拆开；Agent 上下文也没有后台监督操作。若研究需要新的操作或并发方式，应先扩展 `core` 契约及 Runtime，再编写调用它的方法。

各子系统职责见 [代码架构](../../README.md)，执行机制见 [Runtime](../../runtime/README.md)，外层经验流程见 [记忆驱动的规划与探索](../../../docs/memory-guided-exploration.md)。

运动规划流程由 `workflows/motion_planning.py` 的 `MotionPlanningWorkflow` 提供，使用 `motion_planning` context：`done → observe → decide → execute`。Runtime 提供仿真和记录能力；关节或末端目标编译位于 robotics，可分别替换。参见 [接入说明](../../../docs/roboprobe-integration.md)。

Shell 工具预设见 [HexaShell](../../../docs/hexashell.md)，Python cells 预设见 [PyRUA-Lean](../../../docs/pyrualean.md)。名称保留用于标识参考配置；公开方法的实现归入 OpenRSI，不在运行时导入第三方方法项目。两者复用统一实验记录和 RoboDojo 控制适配器。

## EMERGE / EmbodiedEvo 预设

`emerge`、`embodied_evo` 复用 AgentContext 的决策—执行契约。`orchestration/assembly` 根据配置装配独立 verifier 或持久代码/知识工具；两个名字表示参考方法预设，不另起服务或日志框架。EMERGE 的显式角色编排由专用预设启用；EmbodiedEvo 的 RoboDojo Playground 已支持刚体同场景 reset，冻结知识可供独立测试使用。具体 Campaign、环境限制和已验证范围由预设及接入说明确定，目录迁移不新增论文复现结论。具体流程与未实现部分见 [接入说明](../../../docs/emerge-embodied-evo.md)。

外层 Campaign 的配置、内外层方法独立选择和 Trial 执行器扩展见[研究流程](../../../docs/research-workflows.md)。它不假定所有内层方法拥有相同运行上下文；内置适配 Agent 与 Exploration，其他宿主通过显式执行器接入。

## 验证与阶段规则

`verified_agent` 对应 `VerifiedAgentWorkflow`：动作/策略反馈后调用注入的验证器，记录连续失败/未知次数；通过验证清零，超过恢复预算停止。每次运行重置该工作流的计数。`emerge` 是带参考提示的预设，复用这段流程。

工作流通过 `context.decide(prepare=callback)` 取得当前观测、已选历史、反馈和本轮服务选项。回调返回新的 `DecisionInput` 继续规划，或返回 `Decision` 提前停止；执行上下文仍负责取消、预算、执行身份和日志。此操作为同步准备阶段，不提供后台监督。

`execution/code/configuration.py::code_session_options()` 把 Playground/Test 转换为 `knowledge_access` 和 `allow_reset`；存储与代码会话不再读取阶段名称。RoboDojo Playground 的刚体同场景 reset 由宿主提供；cloth/fluid 不支持该快照重置，其他后端不能仅凭权限设置获得重置能力。

`code_dialogue` 与模型 transport 解耦：更换流程时实现相同 context，重用 Execution 的请求重试、图片处理和代码执行，以及共享记录机制。`verification` 能力通过 `configure_verification` 接口装配，不要求用户工作流继承某个参考方法类。 验证结果会跨 `plan.read/push/resolve` 等只读操作保留，并携带被验证的调用、控制步与 `fresh` 标记；后续动作会重新验证，每条轨迹开始时清空。
