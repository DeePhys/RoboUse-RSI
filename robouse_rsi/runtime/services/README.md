# 服务与角色绑定

服务定义“连接哪个模型或环境”，角色定义“用它做什么”。同一个 API 可以绑定规划、检测和干预角色，也可以为每个角色指定不同模型。

```text
组件生成输入 → RoleClient → ServiceRuntime → Integration → 模型 / 仿真器
                    角色参数、会话、权限       协议与连接
```

## 服务绑定与流程分开设置

绑定 `screen → Qwen`、`judge → GPT` 只决定由谁提供能力。何时筛查、是否连续报警后才升级、修复后是否验证，由 [Methods](../../methods/README.md) 决定；Runtime 通过这些角色执行调用。仅增加一个角色不会自动把它加入当前流程。

服务的 `CallContext` 携带调用身份；工作流的 `run(context)` 接收执行能力；模型消息上下文承载观测和历史。这三类 context 各有用途，不会因为共用一个服务而自动合并。

## 代码分工

以下路径相对 `robouse_rsi/`：

| 位置 | 职责 |
| --- | --- |
| `core/services.py` | ServiceSpec、RoleBinding、CallContext、ServiceAdapter 和 AdapterRegistry |
| `runtime/services/core.py` | ServiceRuntime、RoleClient；延迟启动、路由、串行调用与关闭 |
| `runtime/services/objects.py` | 将本地对象和已有环境绑定为服务，约束创建线程 |
| `runtime/services/assembly.py` | `build_services(config)`，由 PipelineConfig 装配服务 |
| `runtime/services/roles.py` | 动作策略、监控器和环境的角色门面与数据转换 |
| `runtime/services/chat_client.py` | Chat 服务装配和多个已部署副本之间的轮换 |
| `config/services.py` | 解析服务定义与角色绑定 |
| `integrations/` | 具体模型、benchmark、provider、RPC 适配器；`registry.py` 注册内置名称 |

## 配置与调用

下面是 Python episode 配置中的服务绑定片段。同一模型服务处理两个角色，采样温度按角色设置。

```json
{
  "services": {
    "vision": {
      "adapter": "chat_http",
      "settings": {"endpoint": "http://127.0.0.1:8301", "model": "qwen38"}
    }
  },
  "bindings": {
    "planner": {"service": "vision", "operation": "generate", "profile": {"temperature": 0.2}},
    "monitor": {"service": "vision", "operation": "generate", "profile": {"temperature": 0.0}}
  }
}
```

- `settings` 配置连接、模型和启动参数；`profile` 配置角色默认调用参数，单次调用可覆盖。
- 凭据使用 `api_key_env` 引用环境变量；不会自动展开 `${...}`。
- 同名 service 在一个 Runtime 中只创建一次，各角色默认拥有独立 session。角色不会自动共享或合并提示历史。

以下示例会向已部署的模型发送两个请求：

```python
from robouse_rsi.config.pipeline import PipelineConfig
from robouse_rsi.runtime.services.assembly import build_services

config = PipelineConfig.load(""${ROBOUSE_RSI_ASSETS}/robouse_rsi/config/services.example.json"")
with build_services(config) as services:
    planner = services.role("planner")
    monitor = services.role("monitor")
    response = planner.call([{"role": "user", "content": "Plan the next step."}])
    diagnosis = monitor.call([{"role": "user", "content": "Check this observation."}])
```

加载配置和构造 Runtime 不发模型请求；服务在首次调用时启动。`describe()` 只返回绑定与操作，不返回凭据。响应仍按适配器协议返回，不会自动把任意文本当作机器人动作。

## 内置适配器

| adapter | 输入 → 输出 | 主要配置 |
| --- | --- | --- |
| `chat_http` | messages → Chat Completions 原始响应 | endpoint、model；可选 api_key_env、timeout |
| `structured_chat` | GenerationInput → 校验后的结构化结果 | endpoint、model；可选 api_key_env、timeout、use_json_schema、enable_thinking |
| `structured_responses` | GenerationInput → 校验后的结构化结果 | endpoint、model；可选 api_key_env（默认 OPENAI_API_KEY）、timeout、network_mode、use_json_schema；profile 支持 effort/max_output_tokens |
| `codex_actions` | Responses 风格上下文 → act 工具响应 | model、可选 binary；调用时传 directory；profile 可设置 effort/timeout |
| `codex_structured` | GenerationInput → 校验后的结构化结果 | model、可选 binary；调用时传 directory；profile 可设置 effort/timeout |
| `native_session` | 持久 SDK 工具会话 | 独立解释器、backend、模型与会话参数，见原生工具指南 |
| `file_relay` | 共享目录请求与回应 | worker 使用独立模型服务，调用证据通过会话与请求 ID 关联 |
| `local_adapter` | 本地隔离适配服务 | adapter、python 与服务设置，如 SAM3 |
| `judge` | SessionInput → JudgeResponse | engine=`api` 或 `qwen`；调用时传 output；continue_session 控制角色会话续接 |
| `policy_http` | InferenceRequest → InferenceResponse | endpoint；可选 timeout/retries；使用二进制 `/v1/infer` 协议 |
| `local_pi05` | 同 policy_http，管理本地 LeRobot Pi0.5 进程 | weights、port、log；可选 python、device、timeout、startup_timeout |
| `policy_rpc` | 原生模型生命周期及 predict_actions | endpoint；可选 timeout；附着已有 RoboUse-RSI policy 服务 |
| `local_policy` | 同 policy_rpc，管理本地模型服务进程 | model、port；可选 benchmark、model_settings、python、log、timeout、startup_timeout |
| `benchmark` | reset/observe/execute/episode_done/result/action_schema | name；settings 为构造参数，reset_options 为场景初始化参数 |
| `http_rpc` | 操作参数 dict → RPC 原始返回值 | endpoint、methods 白名单；可选 read_operations、exclusive、timeout |

`GenerationInput` 在 `core/model_input.py`；`SessionInput`、`JudgeResponse` 在 `integrations/providers/judge_contracts.py`。`judge` 的 API 引擎支持完整 Responses endpoint、api_key_env 和 proxy；Qwen 引擎沿用 QWEN_HOST/QWEN_PORTS。原生结构化审查可通过 `structured_chat` 接 Qwen，或通过 `structured_responses` 接 GPT Responses。两者都保留输入图片顺序、校验结果，历史由 context 模块选择。Qwen 的论文无思考设置为 `enable_thinking: false`。Responses 的 `network_mode: system` 使用系统代理配置，`direct` 为直接连接。

适配器不安装依赖、不下载权重、不推断机器人动作格式。模型、checkpoint、benchmark 和执行环境必须匹配。

## 接入动作策略与环境

下面是装配片段：`environment` 是调用方已创建的原生 RoboDojo 环境；`encode_plan` 将 ModelContext 转为所选模型请求，`decode_action` 将响应转为 ActionChunk。`config` 使用上面的 PipelineConfig。

```python
from robouse_rsi.config.services import parse_services
from robouse_rsi.integrations.benchmarks.codecs.robodojo import RoboDojoCodec
from robouse_rsi.orchestration.registry import builtin_workflows
from robouse_rsi.orchestration.assembly.pipeline import build_context, build_memory
from robouse_rsi.runtime.runners.episode import EpisodeRunner
from robouse_rsi.runtime.services import RoleBinding, ServiceRuntime, ServiceSpec, builtin_registry
from robouse_rsi.runtime.services.objects import EnvironmentAdapter

registry = builtin_registry()
registry.register(
    "official_environment", lambda spec: EnvironmentAdapter(environment, RoboDojoCodec())
)
definitions, bindings = parse_services(config.services, config.bindings)
definitions["sim"] = ServiceSpec("official_environment")
bindings["environment"] = RoleBinding(
    "sim", ("reset", "observe", "execute", "episode_done", "result", "action_schema")
)
workflow = builtin_workflows().build({"name": "episode"}, context_kind="episode")
with ServiceRuntime(definitions, bindings, registry) as services:
    runner = EpisodeRunner.from_services(
        services=services,
        policy_role="planner",
        context=build_context(config),
        memory=build_memory(config),
        workflow=workflow,
        encode=encode_plan,
        decode=decode_action,
    )
    result = runner.run()
```

切换为 VLA 时使用 `policy_role="vla"` 并提供对应编码/解码函数。`ServiceMonitor(client, encode, decode)` 可接入 MonitorPipeline，解码结果须为 MonitorResult。检测和干预可使用独立模型，实际调用时机由 workflow 决定。

原语调用使用 `ModelAPI(service=tools_role)`；直接连接远程原语服务使用 `execution.tools.remote.connect_tools(endpoint)`。两种方式都经过公共能力白名单和参数校验。

## 运行边界

- 同一 service 实例内调用串行，不同实例可并行。需要规划和监控并行时，配置两个服务实例。
- 有状态策略/环境的写操作由单个 session 独占；只读操作可按声明共享。`predict_actions` 在一次服务端调用内完成 update_obs/get_action。
- EnvironmentAdapter 在创建线程执行仿真操作。RoboDojo 的 SimulationApp 初始化仍由仿真宿主管理，不能由任意 HTTP 工作线程创建或操作渲染环境。
- Runtime 关闭时拒绝新调用并等待已接受调用完成；回收自己启动的进程，附着的远程服务不会被自动关闭。这不提供跨 Runtime 或跨进程的全局锁。
- 配置入口不同：`agent --config` 使用 Agent 配置；RoboDojo 原生监督使用 `--reviewer-config`；Python episode 使用 PipelineConfig + `build_services`。旧 `run --config` 不接受任意 services/bindings。

CLI 预览：

```bash
python -m robouse_rsi agent --config "${ROBOUSE_RSI_ASSETS}/robouse_rsi/config/agent.example.json" --dry-run
```

ICL 与监督的实际启动方式见 [配置与启动](../../recipes/launch/README.md)和 [RoboDojo 监督](../../orchestration/supervision/NATIVE.md)。服务生命周期与 RPC 往返由 `tests/test_services.py` 等测试覆盖；这与真实模型任务成功率是不同的验证范围。

## 调用记录

`ServiceRuntime(..., recorder=episode_recorder)` 记录角色、服务、会话、请求参数和输入输出附件。嵌套操作通过上下文关联到决策与工具调用；记录器支持后台筛查线程。凭据字段不会进入配置和事件，原生 SDK 内部不可见的上下文不声称已捕获。详见 [实验记录格式](../RECORDING.md)。

### 关闭与取消

`ServiceRuntime.close(timeout=30)` 限制等待在途调用的时间，关闭期间拒绝新调用。超时会设置 `CallContext.cancel` 并抛出 `TimeoutError`；调用停止后应再次 `close()`，资源仍归当前 Runtime 持有。适配器在原调用线程执行 `close`，保留仿真器的线程要求。第三方适配器须为自己的网络请求与资源释放设置超时；此接口不会强杀任意 Python 线程。

`local_policy` 在创建日志、临时配置或子进程前检查所选模型的本地权重与 tokenizer 文件。检查实现位于 `integrations/models/preflight.py`；文件存在不等于 GPU、模型依赖及权重内容已经通过加载验证。

原生会话、参考 Pi0.5 和 SAM3 的完整部署示例见 [原生工具指南](../../../docs/native-tool-setup.md)。文件中转的客户端实现为 `integrations/providers/file_relay.py`，worker 调度为 `runtime/services/file_relay.py`；二者需访问同一个共享目录，不能仅配置服务名就建立远程网络通道。
