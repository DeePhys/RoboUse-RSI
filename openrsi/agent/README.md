# 通用 Agent 与能力调用

Agent 是可替换的决策组件：读取任务、观测和历史，返回工具调用、结构化结果或结束当前委托的决定。它不拥有环境、执行账本、模型凭据或完整实验循环。检测、干预、直接控制、原语操作和 VLA 委托是不同的配置与组合，不是按论文或模型名称新增的 Agent 类。

## 职责与文件

| 模块 | 职责 |
| --- | --- |
| `agent/contracts.py` | `Agent.decide()` 协议及共享决策类型的公开入口 |
| `agent/model_agent.py` | `ModelAgent` 生成通用决定；`StructuredAgent` 返回已有 schema 定义的判断 |
| `agent/policies.py` | 指令、允许使用的工具、单次调用数量和结果格式 |
| `core/decisions.py` | `DecisionInput`、`Decision`、`ToolCall`、`ToolOutcome`、`ToolResult` 等无厂商依赖的数据类型 |
| `context/decision.py` | 构造模型输入、图像附件、输出 schema；只消费公共 Observation；原始环境字典留在 benchmark 适配器 |
| `tools/capabilities.py` | 能力名称、参数 schema、执行效果与处理函数的注册及校验 |
| `runtime/agent_loop.py` | 模型决策与工具执行循环、调用去重、执行边界、取消和预算 |
| `runtime/capability_execution.py` | 动作执行、原语适配和有步数上限的策略委托 |
| `runtime/agent_run.py` | 配置到服务、Agent、工具和记忆的装配 |
| `services/structured_chat.py` | Qwen 等 chat-compatible 多模态模型的结构化服务适配 |
| `memory/tool_memory.py` | 工具交互写入现有 `MemoryStore`，使用已有 full/anchor 视图 |

```text
runtime 构造 DecisionInput
  → Agent 调用 context 组装信息
  → services 请求模型
  → Agent 返回 Decision
  → runtime 校验并执行能力调用
  → 保存实际反馈和新观测到 memory
  → 下一轮 DecisionInput
```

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
- `memory.inspect`：配置入口提供的只读工具，按 `call_id` 查询底层执行记录。
- 自定义只读或运动能力：注册 `Capability` 和返回 `ToolOutcome` 的处理函数。

VLA 在一次委托开始和结束时重置预测缓存，避免在原语操作之后继续使用旧动作。委托指令传入策略观测，不改写环境任务指令。环境成功判定仍使用原任务。

当前执行循环是同步、单线程拥有环境的实现。取消通过 `threading.Event` 协作进行：VLA 在控制步边界检查取消；已有同步原语完成或自身中断后归还控制。正在阻塞的模型请求受服务 timeout 约束，不承诺立即中断进程或网络请求。新通用循环不自动提供旧监督器的后台筛查调度。

## Python 接入

下面的 `environment`、`codec`、`services` 和策略函数由调用方建立，环境已经 reset，或正处于需要接管的位置。策略函数必须返回 `ActionChunk`。

```python
from openrsi.agent import DecisionPolicy, ModelAgent
from openrsi.runtime.agent_loop import AgentRunner
from openrsi.runtime.capability_execution import PolicyBinding, RobotCapabilities
from openrsi.tools.capabilities import CapabilityRegistry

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

直接控制时，使用 `robot.register_actions(tools, parameters=..., decode=...)`。`decode` 接收参数和当前观测，返回 `ActionChunk`；可以调用 `robot.actions.convert_action_tensor` 实现末端增量转换，也可以输出当前 benchmark 接受的关节目标。原语和策略可以注册到同一个工具集合。

Agent 从中途接管时，新的工具记忆以接管步数为起点，不重置机器人，也不虚构此前历史。若需要此前证据，应显式提供已有记忆或触发信息。

## 配置与 CLI

```bash
.venv/bin/python -m openrsi agent \
  --config openrsi/config/agent.example.json --dry-run
```

dry-run 检查角色和能力配置，不启动模型或仿真。示例展示 RoboCasa 环境服务和直接动作；实际运行前需按本机资源调整 benchmark 设置和模型服务。去掉 `--dry-run` 并指定一个尚不存在的 `--output` 目录后才启动运行。

要启用 VLA 委托，在配置中注册策略服务及支持 `reset`、`predict_actions` 的角色，再增加：

```json
{
  "policies": {
    "pi05": {"role": "vla", "observation_format": "robodojo"}
  },
  "max_policy_steps": 30
}
```

同时把 `policy.run` 加入 `agent.policy.allowed_tools`。CLI 当前提供 `robodojo` 和 `canonical` 两种策略观测编码，以及原生命令字典列表的动作解码。其他模型/benchmark 数据格式应显式增加适配器；Python 接口可直接注入对应的 `PolicyBinding` 与动作转换器。

CLI 保存每轮模型输入输出（由服务适配器负责）、`result.json`、`memory.json`、`observations.json` 和按父调用 ID 命名的执行 trace。`result.json` 记录本次委托的终止原因，不把 Agent 报告当作环境评分。文件用于审查；运行时从内存中的记忆获取历史，不重新读取这些文件。

## Qwen 检测、GPT 干预

已有 RoboDojo 窗口监督入口保留它的有界后台筛查状态机，检测和专家调用改为使用统一 `StructuredAgent`。通过 `openrsi.cli.run_commands.robodojo` 的 `--reviewer-config` 可以分别绑定 `screen` 和 `judge`。

配置见 [reviewers.example.json](../config/reviewers.example.json)：

```text
screen → structured_chat → 本地 Qwen
judge  → codex_structured → GPT
```

这两个适配器接收同一种 `prompt / images / schema` 请求，并在返回前校验 JSON。Qwen 需已运行兼容的多模态 chat endpoint；示例中的模型别名和端口需与部署一致。模型服务是否支持原生 JSON schema 约束可通过 `use_json_schema` 配置；即使关闭服务端约束，本地仍校验返回结果。同一个服务可绑定多个角色，角色指令与上下文不自动合并。

## 记忆与旧 ICL 路径

工具交互复用 `MemoryUnit`，通过 `CapabilityProtocol` 转换为 proposal、feedback、execution 和前后观测引用。完整执行记录保留在存储中；full/anchor 只决定本轮导出的上下文。

一次 `policy.run` 是一个上层交互，其内部控制步使用 `parent_call_id` 和 trace ID 关联。默认上下文给出执行摘要、前后观测和 trace 引用，需要细节时再查询。原语执行的细粒度反馈由原语控制器提供，runtime 不把整个原语伪装成一个已执行控制步。

原有 RoboDojo ICL 策略的特殊上下文、回执和 RPC 生命周期仍由 `runtime/icl/` 保留，以维持已有实验的输入输出语义；旧 `agent/icl.py`、`agent/inference_budget.py`、`agent/observation_state.py` 已迁出，不保留转发文件。原来的 `openrsi icl` 命令继续使用该策略适配器。新 Agent 循环不宣称已数值复现旧轨迹，也不把旧单体策略作为通用 Agent 的基类。

## 验证范围

`tests/test_agent_capabilities.py` 覆盖原语 → VLA → 直接动作的同一轨迹、真实步数记忆、委托截断、取消、零步拒绝、部分执行后异常、重复调用防重放、中途接管、full/anchor 视图、服务角色配置、图像协议和 CLI dry-run。测试使用确定性环境与模型响应，不代表新路径已完成真实 GPU benchmark 或在线模型的效果验证。
