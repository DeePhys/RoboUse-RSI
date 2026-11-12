# 通用 Agent 与能力调用

Agent 是可替换的决策组件：读取任务、观测和历史，返回工具调用、结构化结果或结束当前委托的决定。它不拥有环境、执行账本、模型凭据或完整实验循环。检测、干预、直接控制、原语操作和 VLA 委托是不同的配置与组合，不是按论文或模型名称新增的 Agent 类。

## 职责与文件

| 模块 | 职责 |
| --- | --- |
| `orchestration/agents/contracts.py` | `Agent.decide()` 协议及共享决策类型的公开入口 |
| `orchestration/agents/model_agent.py` | `ModelAgent` 生成通用决定；`StructuredAgent` 返回已有 schema 定义的判断 |
| `orchestration/agents/native_tools.py` | 在持久原生工具会话中接收决定和返回执行反馈 |
| `orchestration/agents/grounded_plan.py` | 基于冻结相对计划的决策组件；每次运动重新定位，复用相同工具执行器 |
| `orchestration/agents/policies.py` | 指令、允许使用的工具、单次调用数量和结果格式 |
| `core/decisions.py` | `DecisionInput`、`Decision`、`ToolCall`、`ToolOutcome`、`ToolResult` 等无厂商依赖的数据类型 |
| `memory/context/decision.py` | 构造模型输入、图像附件、输出 schema；只消费公共 Observation；原始环境字典留在 benchmark 适配器 |
| `execution/tools/capabilities.py` | 能力名称、参数 schema、执行效果与处理函数的注册及校验 |
| `evaluation/verification/subgoal.py` | 独立的 `SubgoalVerifier.verify()`；只返回验证结果与证据 |
| `orchestration/workflows/verified_agent.py` | 何时验证、连续恢复次数、继续规划或停止；不放进Agent组件 |
| `orchestration/workflows/agent.py` | 决策与工具调用的流程顺序，可独立替换 |
| `orchestration/agents/runner.py` | 决策/执行上下文、调用去重、执行边界、取消和预算 |
| `execution/actions/capabilities.py` | 动作执行、原语适配和有步数上限的策略委托 |
| `orchestration/assembly/agent.py` | 配置到服务、Agent、工具和记忆的装配 |
| `integrations/providers/structured_chat.py` | Qwen 等 chat-compatible 多模态模型的结构化服务适配 |
| `memory/tool_memory.py` | 工具交互写入现有 `MemoryStore`，使用 full/anchor/recent 视图 |

```text
runtime 构造 DecisionInput
  → Agent 调用 context 组装信息
  → 注入的服务经 integrations 请求模型
  → Agent 返回 Decision
  → runtime 校验并执行能力调用
  → 保存实际反馈和新观测到 memory
  → 下一轮 DecisionInput
```

## Agent 与 AgentWorkflow

Agent 决定“下一次调用哪个工具、参数是什么”；`orchestration/workflows/agent.py` 决定“决策后执行工具，再返回决策”。`orchestration/agents/runner.py` 实现 `decide / execute / finish`，负责预算、去重、真实步数和记忆记录。

因此，LLM 直接生成动作、调用原语和委托 VLA 可以共用同一个 `AgentWorkflow`。例如 LIBERO-PRO 的沙拉酱入篮由模型选择 `pi0_pick → move_to → release`，这个顺序没有写死在 Workflow 中。配置 `method.name: agent` 本身不会增加独立监督或多次尝试；后者由 `exploration` 的外层 `attempt()` 装配内部 Agent。

`NativeToolAgent` 使用持久原生模型会话，循环中的一次 `decide()` 不表示重新创建模型会话。流程代码与扩展边界见 [Methods 指南](../../methods/README.md)。

## 三类决定

`Decision.kind` 支持：

- `call`：非空的工具调用列表，`result=None`。模型只提出请求，尚未执行。
- `result`：无工具调用，返回结构化判断；调度方决定如何使用它。
- `finish`：无工具调用，结束当前委托并提交报告。它不代表 benchmark 原生成功。

模型返回的 JSON 示例：

```json
{
  "kind": "call",
  "calls": [{
    "name": "policy.run",
    "arguments": {
      "policy": "pi05",
      "instruction": "接近并抓住剪刀",
      "max_steps": 30
    }
  }],
  "result": null,
  "note": "先委托策略完成接近，读取真实执行结果后重新判断。"
}
```

调用 ID 由本地适配器生成，runtime 拒绝重复 ID。先检查整批调用的名称和参数，再开始执行；出现错误、中断、取消或环境终止后，不执行该批剩余操作。请求失败不会自动重放机器人动作。

## 工具与服务分别表示什么

工具是 Agent 可以请求的操作；服务是模型或执行能力的连接方式。例如 `policy.run` 是工具，其内部可以通过 `policy_rpc` 服务调用 Pi0.5，再经环境 codec 执行动作。

- `robot.execute_chunk`：显式动作批次。参数 schema 和动作转换器由机器人适配方提供，不固定为 14 维。
- 原语工具：通过 `register_primitive()` 注册已有 `ModelAPI` 或本地控制操作。实际步数取执行前后观测差值。
- `policy.run`：委托选定策略执行，最多运行配置允许的控制步数。每批动作重新使用最新观测；超过剩余预算的后缀会被丢弃。
- 可配置策略 skill（示例名 `pi0_pick`）：调用 VLA，并根据公开机器人状态提前停止，支持按动作或 chunk 检查。启发式成功不等于任务成功。
- 文件经验工具 `read_text_file / list_dir / write_text_file`：只开放指定经验库和本轮产物目录；探索模式可写自己的 inbox。
- `memory.inspect`：配置入口提供的只读工具，按 `call_id` 查询底层执行记录。
- 自定义只读或运动能力：注册 `Capability` 和返回 `ToolOutcome` 的处理函数。

VLA 在一次委托开始和结束时重置预测缓存，避免在原语操作之后继续使用旧动作。委托指令传入策略观测，不改写环境任务指令。环境成功判定仍使用原任务。

当前执行循环是同步、单线程拥有环境的实现。取消通过 `threading.Event` 协作进行：VLA 在控制步边界检查取消；已有同步原语完成或自身中断后归还控制。正在阻塞的模型请求受服务 timeout 约束，不承诺立即中断进程或网络请求。新通用循环不自动提供旧监督器的后台筛查调度。

## 原语清单与开放范围

当前能力分为感知、动作、策略调用，以及组合执行和恢复。下面的“已实现”表示项目内有对应代码；是否能被本轮 LLM 调用，还取决于 benchmark、运行入口、工具注册和角色权限。

### 感知与状态

| 能力 | 作用 | 调用范围 |
| --- | --- | --- |
| `meta()` | 读取环境和接口元信息 | 公共 ModelAPI，RPC 名为 `env_meta` |
| `state()` | 读取机器人当前状态 | 公共 ModelAPI，RPC 名为 `read_state` |
| `render()` | 获取相机图像 | 公共 ModelAPI |
| `unproject(row, col, camera)` | 根据深度和相机标定，把像素转换成三维位置 | 公共 ModelAPI；需要后端提供深度/标定 |
| `segment(text_prompt, camera)` | SAM3 文本分割，返回 mask 中心像素与置信度 | 可选独立服务；需安装依赖和权重，真实模型尚未验证 |
| `view_env_state` / `back_project` | RoboDojo 当前观测与标定深度查询 | `serve robodojo --rollout agent` 的可配置 service_tools |
| `locate` / `locate_region(bbox)` | 查询图像区域的三维中心、范围和最高表面点 | RoboTwin 的计划操作 / 后端方法 |

`unproject` 和 `locate` 是几何查询；目标像素或区域由调用方提供，不会自动识别目标物体。底层还包含点云、支撑面拟合、物体区域分割和抓取姿态计算，位于 [robotics/perception/grasp.py](../../robotics/perception/grasp.py)，这些函数没有自动成为 LLM 工具。

### 基础动作

| 原语 | 作用 | 已有实现 |
| --- | --- | --- |
| `move_to(xyz)` | 将末端移动到指定位置 | RoboCasa / RoboDojo / RoboTwin |
| `nudge(dxyz)` | 相对当前位置平移，例如向上移动 5 cm | RoboCasa / RoboDojo / RoboTwin |
| `lift(dz)` | 沿竖直方向移动，是平移的便捷封装 | RoboCasa / RoboDojo / RoboTwin |
| `rotate(drot)` | 调整末端姿态 | RoboCasa / RoboDojo / RoboTwin |
| `gripper(open/close)` | 打开或关闭夹爪 | RoboCasa / RoboDojo / RoboTwin |
| `retreat(...)` | 运动到接管时等已记录的位置；不回滚场景 | 三个 benchmark，目标选择细节不同 |
| `move_both(...)` | 同时移动两只机械臂 | RoboTwin |
| `lift_both(dz)` | 双臂同时抬升 | RoboTwin |
| `move_base(...)` | 控制移动底座 | RoboCasa，需要对应机器人动作空间 |

前五项属于公共 ModelAPI；其余为 benchmark 专属能力，不能直接当作同名 ModelAPI 方法调用。`retreat`、`move_both`、`lift_both` 可通过支持它们的 `execute_plan` 后端执行；`move_base` 是 RoboCasa 控制层能力。实现位于 [integrations/benchmarks/control](../../integrations/benchmarks/control)。

坐标系、旋转表示、机械臂选择和执行限幅由具体后端约定，不能只凭相同函数名跨环境复用参数。公共 RPC 工具的夹爪数值为 `[-1, 1]`，原生双臂动作的夹爪值为 `[0, 1]`，转换由各自协议负责。

### 策略调用与直接动作

| 能力 | 作用 | 调用范围 |
| --- | --- | --- |
| `policy.run` | 选择 VLA/WAM、指定子任务和最大控制步数，执行后交回控制 | 通用 Agent；需注册对应 `PolicyBinding` 或配置策略角色 |
| `resume_policy(num_chunks)` | 让当前配置的策略继续执行若干动作块 | 公共 ModelAPI；RPC 仍名为 `call_cosmos`，不限于 Cosmos |
| 计划中的 `policy` 操作 | 在恢复计划中插入当前策略续跑 | 支持该操作的恢复后端，受干预预算限制 |
| `robot.execute_chunk` | 执行显式动作序列 | 通用 Agent；schema 和解码器决定动作格式 |
| `act` | 提交 `[T, 14]` 动作序列，获取实际执行反馈 | RoboDojo ICL 专用工具协议，动作解释由 ICL 配置决定 |

`policy.run` 是有内部闭环的高层能力：可执行多个控制步，每次预测读取最新观测，结束后把真实反馈交给 LLM。`resume_policy` 和计划中的 `policy` 沿用当前服务配置，不等价于任意选择新模型和新子任务。

### 组合执行与恢复

| 能力 | 作用 | 调用范围 |
| --- | --- | --- |
| `execute_plan` | 顺序执行原语列表，处理预算、失败和中断 | 公共 ModelAPI；允许的计划操作由后端决定 |
| `aim` | 根据深度寻找抓取位置，调整姿态并尝试抓取 | RoboCasa 的复合恢复操作，通过计划调用 |
| `scripted_grasp` | 张爪 → 接近 → 下降 → 闭合 → 抬升 | RoboCasa 底层脚本式抓取，未直接加入公共工具白名单 |
| `reset_window` | 恢复到当前干预窗口的起始快照 | 公共接口中保留，需恢复后端支持并允许；不是 episode reset 或运动原语 |

`aim`、`scripted_grasp` 是多个基础动作的组合；`execute_plan` 是执行容器；`reset_window` 是仿真恢复操作。它们不应都按单个底层控制步计数。

### 哪些能力会实际给到 LLM

调用需要同时满足：**后端实现 → 注册工具并提供参数 schema → 加入 Agent 的 `allowed_tools` → 通过服务权限和执行预算校验**。固定 RPC 白名单见 [tools/registry.py](../../execution/tools/registry.py)，参数接口见 [tools/api.py](../../execution/tools/api.py)。

- **通用 Agent**：Python 可通过 `register_primitive()` 绑定运动操作，通过 `CapabilityRegistry.register()` 绑定感知等能力。CLI 的 `primitives` 配置目前只接受公共白名单中标为 `motion` 的操作；不是上述所有能力都能直接填进该配置。策略委托单独通过 `policies` 配置启用。
- **RoboDojo ICL 直控**：LLM 使用 `act` 提交动作序列，经转换和 IK 执行，不直接选择 `move_to`、`nudge` 等命名原语。
- **RoboDojo 原生窗口监督**：修复计划仅开放 `nudge / rotate / gripper`，由 `execute_plan` 执行；没有开放任意策略委托或快照回滚。已有剪刀监督实跑使用这条路径，见[监督运行指南](../supervision/NATIVE.md)。
- **其他恢复流程**：RoboCasa/RoboTwin 等已有后端支持更多计划操作；具体 schema、参数和预算仍由对应执行器限制。

因此，公共工具白名单、benchmark 已实现的控制能力，以及某次实验实际允许调用的工具，是三个不同范围。

## Python 接入

下面的 `environment`、`codec`、`services` 和策略函数由调用方建立，环境已经 reset，或正处于需要接管的位置。策略函数必须返回 `ActionChunk`。

```python
from openrsi.orchestration.agents import DecisionPolicy, ModelAgent
from openrsi.orchestration.agents.runner import AgentRunner
from openrsi.execution.actions.capabilities import PolicyBinding, RobotCapabilities
from openrsi.execution.tools.capabilities import CapabilityRegistry

robot = RobotCapabilities(
    environment,
    codec,
    policies={"pi05": PolicyBinding(predict_pi05, reset_pi05)},
)
tools = CapabilityRegistry()
robot.register_policy(tools, max_steps=30)

agent = ModelAgent(
    services.role("operator"),
    DecisionPolicy(
        instructions="根据当前观测和真实执行反馈推进任务。",
        allowed_tools=("policy.run",),
    ),
)
runner = AgentRunner(
    agent=agent,
    tools=tools,
    observe=robot.observe,
    episode_done=robot.done,
    max_decisions=20,
    max_tool_calls=20,
    call_options=lambda turn: {"directory": f"runs/my-agent/decision-{turn:04d}"},
)
result = runner.run()
```

直接控制时，使用 `robot.register_actions(tools, parameters=..., decode=...)`。`decode` 接收参数和当前观测，返回 `ActionChunk`；可以调用 `robotics.representations.conversion.convert_action_tensor` 实现末端增量转换，也可以输出当前 benchmark 接受的关节目标。原语和策略可以注册到同一个工具集合。

Agent 从中途接管时，新的工具记忆以接管步数为起点，不重置机器人，也不虚构此前历史。若需要此前证据，应显式提供已有记忆或触发信息。

## 配置与 CLI

```bash
.venv/bin/python -m openrsi agent \
  --config openrsi/config/agent.example.json --dry-run
```

dry-run 检查工作流、角色和能力配置，不启动模型或仿真。示例展示 RoboCasa 环境服务和直接动作；实际运行前需按本机资源调整 benchmark 设置和模型服务。去掉 `--dry-run` 并指定一个尚不存在的 `--output` 目录后才启动运行。

要启用 VLA 委托，在配置中注册策略服务及支持 `reset`、`predict_actions` 的角色，再增加：

```json
{
  "policies": {
    "pi05": {"role": "vla", "observation_format": "robodojo"}
  },
  "max_policy_steps": 30
}
```

同时把 `policy.run` 加入 `agent.policy.allowed_tools`。CLI 当前提供 `robodojo`、`libero` 和 `canonical` 三种策略观测编码，以及原生命令字典列表的动作解码。其他模型/benchmark 数据格式应显式增加适配器；Python 接口可直接注入对应的 `PolicyBinding` 与动作转换器。

CLI 保存每轮模型输入输出（由服务适配器负责）、`result.json`、`memory.json`、`observations.json` 和按父调用 ID 命名的执行 trace。`result.json` 记录本次委托的终止原因，不把 Agent 报告当作环境评分。文件用于审查；运行时从内存中的记忆获取历史，不重新读取这些文件。

## Qwen 检测、GPT 干预

RoboDojo 窗口监督由 `WindowSupervisionWorkflow` 决定筛查和复核顺序，Runtime 保留有界后台筛查与主线程执行。检测和专家调用使用统一 `StructuredAgent`。`openrsi serve robodojo --rollout supervised --reviewer-config ...` 可分别绑定 `screen` 和 `judge`。

配置见 [reviewers.example.json](../../config/reviewers.example.json)：

```text
screen → structured_chat → 本地 Qwen
judge  → codex_structured → GPT
```

这两个适配器接收同一种 `prompt / images / schema` 请求，并在返回前校验 JSON。Qwen 需已运行兼容的多模态 chat endpoint；示例中的模型别名和端口需与部署一致。模型服务是否支持原生 JSON schema 约束可通过 `use_json_schema` 配置；即使关闭服务端约束，本地仍校验返回结果。同一个服务可绑定多个角色，角色指令与上下文不自动合并。

## 记忆与旧 ICL 路径

工具交互复用 `MemoryUnit`，通过 `CapabilityProtocol` 转换为 proposal、feedback、execution 和前后观测引用。完整执行记录保留在存储中；full/anchor 只决定本轮导出的上下文。

一次 `policy.run` 是一个上层交互，其内部控制步使用 `parent_call_id` 和 trace ID 关联。默认上下文给出执行摘要、前后观测和 trace 引用，需要细节时再查询。原语执行的细粒度反馈由原语控制器提供，runtime 不把整个原语伪装成一个已执行控制步。

原有 RoboDojo ICL 策略的特殊上下文、回执和 RPC 生命周期仍由 `execution/policies/icl/` 保留，以维持已有实验的输入输出语义；通用 `orchestration/agents` 只负责一次决策，不承载该策略的运行状态。原来的 `openrsi icl` 命令继续使用该策略适配器。新 Agent 循环不宣称已数值复现旧轨迹，也不把旧单体策略作为通用 Agent 的基类。

## 验证范围

`tests/test_agent_capabilities.py` 覆盖原语 → VLA → 直接动作的同一轨迹、真实步数记忆、委托截断、取消、零步拒绝、部分执行后异常、重复调用防重放、中途接管、full/anchor 视图、服务角色配置、图像协议和 CLI dry-run。测试使用确定性环境与模型响应，不代表新路径已完成真实 GPU benchmark 或在线模型的效果验证。

文件经验、抓取技能、探索与冻结相对计划的组合配置见 [记忆驱动的规划与探索](../../../docs/memory-guided-exploration.md)。

`native_tools.py` 将持久 provider 工具会话接到相同的 Decision 接口。它每次只返回一个已注册工具调用，由 runtime 执行后传回真实反馈；任务终止时也会交付最后一次回执。`agent.kind: native_tools` 采用 provider 自身的会话上下文，不能再叠加 `anchored/recent` 采样。安装和完整示例见 [原生会话指南](../../../docs/native-tool-setup.md)。

可选 `planning` 在每次决策中注入显式计划栈，并开放 `plan.read / plan.push / plan.resolve`；配置预测与评分服务后可开放 `plan.imagine`。计划状态不随历史采样丢失，预测结果不计作机器人执行。配置与限制见[研究流程](../../../docs/research-workflows.md)。

## 启用通用动作后验证

在已有Agent配置上选择 `method.name: verified_agent`，添加 `verification: {verifier_role: verifier, max_recoveries: 2}`，并在 `bindings` 中绑定 `verifier` 的 `generate` 操作。完整示例见 [verified_agent.example.json](../../config/verified_agent.example.json)。可选 `workspace` 显式提供技能文档；默认不附加参考方法的提示。

`emerge` 仍是参考预设，选择同一验证工作流并注入其通用提示。验证器可以独立调用或被另一工作流使用；仅此同步闭环不表示已覆盖论文全部能力。
