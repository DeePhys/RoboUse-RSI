# 统一服务层

服务层负责“如何连接/启动、能调用哪些操作、何时释放资源”。功能角色负责“为什么调用、如何构造请求、如何解释结果”。MemoryUnit 和 memory in/out 协议保持独立。

```text
Memory → Context → planner / monitor / vla（角色 + 输入输出转换）
                         ↓ binding：service + operation + profile
                  ServiceRuntime（生命周期、会话、操作校验）
                         ↓ adapter
              模型 HTTP / 本地模型进程 / RPC / 本地仿真
                         ↓
                  Observation / ExecutionReceipt → Memory
```

## 代码构成

- `core.py`：ServiceSpec、RoleBinding、CallContext、AdapterRegistry、ServiceRuntime、RoleClient。
- `config.py`：解析服务定义和角色绑定；拒绝未知字段/不存在的服务。
- `adapters.py`：内置服务适配器；注册表是显式的，不会动态导入配置提供的任意类。
- `roles.py`：ServiceActionPolicy、ServiceMonitor，以及 EpisodeRunner 使用的环境门面。

服务的 `operations` 是可调用的能力契约；角色名不决定传输协议。一个 `generate` 服务可以绑定 planner、monitor 等角色。同一个 runtime 中同名服务只初始化一次，各 RoleClient 默认有不同的 session，每次调用还有独立 request_id。`judge` 的续接句柄按 `(role, session)` 保存；`chat_http` 本身无对话状态，历史由调用者/memory 提供。

## 配置与调用

完整配置示例：`openrsi/config/services.example.json`。

```json
{
  "services": {
    "vision": {
      "adapter": "chat_http",
      "settings": {
        "endpoint": "http://127.0.0.1:8301",
        "model": "qwen38"
      }
    }
  },
  "bindings": {
    "planner": {
      "service": "vision", "operation": "generate",
      "profile": {"temperature": 0.2}
    },
    "monitor": {
      "service": "vision", "operation": "generate",
      "profile": {"temperature": 0.0}
    }
  }
}
```

`settings` 是连接/启动配置，`profile` 是角色调用的默认参数，单次调用的参数可覆盖 profile。模型名和认证配置属于 service，不能通过角色参数覆盖。远程认证使用 `settings.api_key_env` 引用环境变量，配置文件不保存 key；不会自动展开 `${...}`。

```python
from openrsi.config.pipeline import PipelineConfig

config = PipelineConfig.load("openrsi/config/services.example.json")
with config.build_services() as services:
    planner = services.role("planner")
    monitor = services.role("monitor")
    response = planner.call([{"role": "user", "content": "Plan the next step."}])
    diagnosis = monitor.call([{"role": "user", "content": "Check this observation."}])
```

加载/构造仅校验，不发送模型请求；首次调用启动相应服务。`describe()` 返回绑定和操作列表，不包含凭据或连接设置。模型响应保留原有协议，不能把任意文本自动当成机器人动作。

## 内置适配器

| adapter | 输入与输出 | 必要配置 / 生命周期 |
|---|---|---|
| `codex_actions` | Responses 风格上下文 → act 工具响应 | model，可选 binary；角色 profile 可设 effort/timeout，调用时指定 directory。使用本机已登录 Codex，每次调用为独立临时会话。 |
| `chat_http` | messages 列表 → chat completions 原始 JSON | endpoint、model；可选 api_key_env、timeout。无付费探测，首个业务请求验证远端可用性。 |
| `judge` | services.judge_contracts 中的 SessionInput → JudgeResponse | engine=`api` 或 `qwen`，可选 model、effort、timeout、retries。每次调用需 output；continue_session 默认 false。 |
| `policy_http` | 现有 InferenceRequest → InferenceResponse | endpoint，可选 timeout/retries；探测 `/health`，调用现有二进制 `/v1/infer` 协议；挂接已有 pi0.5/Cosmos 服务。 |
| `local_pi05` | 同 policy_http | python、weights、port、log；可选 device、timeout、startup_timeout。用内置 LeRobot pi0.5 服务定义启动子进程，等待健康检查，退出回收进程。 |
| `local_policy` | 注册模型的统一生命周期 | model、port；可选 benchmark、model_settings、python、log、timeout；默认项目 `.venv`，启动失败回收进程与临时配置。 |
| `policy_rpc` | reset/update_obs/get_action/predict_actions 与批量接口 | endpoint、可选 timeout；附着远程 OpenRSI policy 服务。 |
| `benchmark` | reset/observe/execute/episode_done/result/action_schema | name=robocasa/robodojo/robotwin，settings 为原生构造参数，reset_options 为场景重置参数。 |
| `http_rpc` | 参数 dict → 原始 RPC 返回值 | endpoint、methods 操作白名单；可选 read_operations、exclusive、timeout。挂接已有服务，关闭客户端不关闭远端。 |

`judge` 的 api 引擎可配置完整 Responses `endpoint`、`api_key_env` 和 `proxy`；托管调用默认直连，proxy 显式配置。原脚本仍兼容原 token 文件。Qwen judge 保留原有 QWEN_HOST/QWEN_PORTS 设置；需要自定义完整 chat URL/认证时用 `chat_http`。

`local_pi05` 的 weights 必须是已有本地目录，python 必须属于装好模型依赖的环境。适配器不会安装依赖或下载权重，也不会转换任务/action space。当前内置服务的模型与 benchmark 兼容性仍由 checkpoint 和已有数据协议决定。

## 接入 EpisodeRunner 与 benchmark

官方 benchmark 仍负责创建具体环境及任务资产。把已经创建的 environment 和现有 codec 注入注册表，即可通过统一服务运行：

```python
from openrsi.services import RoleBinding, ServiceRuntime, ServiceSpec, builtin_registry
from openrsi.services.adapters import EnvironmentAdapter
from openrsi.services.config import parse_services
from openrsi.runtime.episode import EpisodeRunner
from openrsi.benchmark.codecs.robodojo import RoboDojoCodec

# environment 由官方 benchmark 创建；encode_plan/decode_action 是任务的转换函数。
registry = builtin_registry()
registry.register(
    "official_environment", lambda spec: EnvironmentAdapter(environment, RoboDojoCodec())
)
definitions, bindings = parse_services(config.services, config.bindings)
definitions["sim"] = ServiceSpec("official_environment")
bindings["environment"] = RoleBinding(
    "sim", ("reset", "observe", "execute", "episode_done", "result", "action_schema")
)
with ServiceRuntime(definitions, bindings, registry) as services:
    runner = EpisodeRunner.from_services(
        services=services,
        context=config.build_context(),
        memory=config.build_memory(),
        encode=encode_plan,
        decode=decode_action,
    )
    result = runner.run()
```

`encode_plan(ModelContext)` 构造对应模型协议输入；`decode_action(response)` 必须返回 ActionChunk。切换为 VLA 时用 `agent_role="vla"`，转换函数对应 InferenceRequest/InferenceResponse。服务层不猜测关节、目标位姿、增量动作之间的转换关系。

监控可用 `ServiceMonitor(client, encode, decode)` 接入 MonitorPipeline，decode 必须返回 MonitorResult。已有 `detection.vlm.call_vlm(..., service=monitor)` 可直接复用绑定的 chat 服务；未提供 service 时，原 base_url 调用也会经过统一适配器。`ModelAPI(service=tools_role)` 可接入 RPC 服务，仍保留原有 model-visible 方法白名单。

`EnvironmentAdapter` 保持创建线程调用约束，observe 返回带 step 的独立快照。环境的 reset/execute 由一个 session 独占，其他角色仅允许绑定只读操作。同一服务实例内调用串行，不同服务实例可以并行；关闭时拒绝新调用并等待已接受的调用结束。这不是跨进程锁，也不阻止绕过该 runtime 的外部客户端。远程 RPC 的服务端权限仍是最终边界。每个 episode 建议使用独立 runtime；同一 runtime 的不同角色可复用模型。

## 当前边界与验证

- 原生 Python EpisodeRunner、VLM 诊断、ModelAPI 已有服务接入路径。
- 旧 shell 驱动及 ICL 命令行入口尚不能消费任意 services/bindings；CLI 明确拒绝带这些字段的运行配置，不会静默忽略。原配置继续可用。
- 没有引入万能 benchmark 启动器：官方任务创建、资产、GPU 初始化仍由已有 benchmark 入口管理。本地环境通过 EnvironmentAdapter 挂接，已有服务通过 http_rpc 挂接。
- tests/test_services.py 验证服务共享/会话隔离、能力检查、环境单写者、HTTP RPC 往返、子进程失败清理，以及经过服务层的两步 episode + memory + monitor。测试不需要真实模型或仿真 GPU。

## RoboDojo 单轨迹实验桥接

```bash
bash openrsi/cli/scripts/run_robodojo.sh 10
```

固定运行一次 `align_blocks`、seed 0/layout 0、zero-shot、`xhigh`，每轮预测/执行窗口
默认为 10（可通过首个参数指定），采用 anchored GAP
记忆；结果在 `runs/services-robodojo/`。此实验需要可用的本机 Codex 登录、既有任务资产和
项目共享的 Isaac Sim 环境，且启动脚本包含 NVIDIA EULA 接受设置，运行前须由用户授权许可。

这条路径实际经过三处服务绑定：

- 模型进程：`planner → codex_actions → Codex CLI`。
- 仿真进程：`policy → policy_rpc → OpenRSI HTTP RPC 策略服务`。
- 仿真进程：`environment → official_environment → 官方 get_obs/take_action/is_episode_end`。

`runtime/icl_rollout.py` 负责逐步反馈、IK 拒绝和跟踪中断；benchmark 负责
场景创建/reset、物理执行和评分。策略由 `runtime/icl/policy.py` 实现，直接使用 `memory`，
不导入第三方 RoboICL，也不安装其 monkey patch。共享 RoboDojo 适配补丁只连接
OpenRSI 的 HTTP 客户端、相机检查和失败保存接口。

每次模型请求保存 `service-call.json`，仿真结果目录保存 `service-bindings.json` 和
`service-calls.jsonl`，用于核验实际路由、会话、调用数、失败状态。上下文/图片/动作/用量仍
保留原实验格式。Codex 的系统提示和图像呈现与论文 API 不同，结果是近似 RoboICL 方案的
实验，而非论文原设定复现。


## 从外部框架迁入的函数职责

| 原职责 | OpenRSI 实现 | 调用时机 |
| --- | --- | --- |
| 对话决策 | `runtime.icl.policy.ICLAgent.get_action/build_payload/_commit_feedback` | 每次重新规划、以及执行后提交真实回执 |
| 观测归档 | `runtime.icl.observations.ObservationState.update_obs/reset` | 每个实际执行步及 episode 开始 |
| 记忆选择/渲染 | `memory.trajectory.TrajectoryMemory/AnchoredTrajectoryMemory` | capture 保存；render_with_frontier 生成 full/anchor 上下文 |
| 动作转换 | `robot.actions.convert_action_tensor/validate_actions` | 模型输出进入执行队列之前 |
| 跟踪中断 | `detection.action_tracking.tracking_receipt/TrackingGuard` | 执行后比较请求目标与真实观测 |
| 相机与标定 | `benchmark.camera_readiness`、`camera_calibration`、`camera_preflight` | 初始预检与每步读取 |
| 示例输入 | `memory.protocols.robodojo.reference_build/reference_bundle/reference_checks` | one-shot 示例选择、来源检查、导入 |
| 消息与缓存 | `context.reference_messages/observation_images/cache` | 构造模型输入，管理可缓存前缀 |
| 模型通信 | `services.responses_http.send_request/read_sse_response`；预算封装位于 `runtime.icl.requests/planner` | HTTP/SSE 或 Codex 服务调用；不执行机器人动作 |
| 仿真循环 | `runtime.icl_rollout.eval_one_episode` | get_action → 逐步 take_action → update_obs → finalize |
| 仿真接入 | `runtime.hosts.robodojo.run_from_options` | 创建 benchmark、绑定准确 layout、reset、调用评测和关闭 |
| 进程编排 | `runtime.icl_run.run_from_options/stop` | 校验资产、启动两进程、读取评分、停止自身子进程 |

这些函数不再读取外部 RoboICL 源码或配置。 benchmark 的 IK 求解与评分仍由
共享 RoboDojo/IsaacLab/cuRobo 提供，OpenRSI 保留调用边界和执行反馈协议。

## 所有权与数据契约

原生模型工厂在 `robot/loading.py`，部署目录在 `config/policies.py`，工作流组装在 `runtime/launch/policy.py`，benchmark 工厂在 `benchmark/loading.py`；接口由 OpenRSI 定义。
XPolicyLab 只作为设计和部分适配代码的来源，保留其许可证，不是运行依赖。
`policy_rpc/local_policy` 使用 `services/policy.py` 的方法白名单与串行调用锁。
`predict_actions` 以一次 RPC 在服务端同一把锁内完成 update_obs/get_action，stateful 服务为 exclusive。
显式批量输入/输出仍属于同一所有者；不把两个独立 episode 当成一个模型会话混用。

三种 benchmark 的原生观测和动作各异，转换在适配器/codec 中完成。角色解耦不取消模型的
机器人、相机、动作空间与 checkpoint 兼容性要求。未注册组合会在模型导入前被拒绝。
Python 的 `benchmark` 服务在调用线程创建环境；RoboDojo 使用 SimulationApp 后再注册，
跨进程仿真通过现有环境服务运行，不能从 HTTP 工作线程直接创建/调用 GPU 渲染环境。

## 本次职责调整

服务层保留传输、协议、操作白名单、角色路由及所属连接/子进程的生命周期。
模型加载、预热和 ICL 工作流装配统一由 `runtime/launch/` 完成；服务端接收已创建的模型。
`responses_http.py` 接收显式连接参数和事件回调，不读取运行预算、不决定重试、不写实验文件。
运行中的预算预留、结算、未知用量阻断和审计文件布局由 runtime 管理。

同一 API 可以承担多个角色，并共享同一个服务实例；同实例调用仍串行。需要监控与规划并行时，可绑定到两个独立服务实例。
`predict_actions` 保证一次观测/预测不被其他请求插入，但不会自动隔离两个 episode 的历史；有状态策略仍需单所有者或独立实例。
