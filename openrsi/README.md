# OpenRSI 代码架构

采用职责分层和显式适配边界。模块按功能归属，命令入口、运行编排、领域策略、外部系统接入分别维护；不以论文名或实验批次划分运行方法。

## 目录职责

| 目录 | 承载的功能 | 不应放入的功能 |
| --- | --- | --- |
| `cli/` | 参数解析、命令分发、终端输出；`scripts/` 只保留兼容转发入口 | 模型算法、相机实现、物理控制、记忆检索规则 |
| `runtime/` | episode 状态机、启动与批次进程生命周期、证据保存、服务宿主、评估与恢复流程 | 通用数据类型、RPC 协议细节、原生传感器算法 |
| `core/` | `Observation`、`Action`、`Interaction` 等共同数据类型，以及 ActionPolicy / Environment / EnvironmentCodec 协议 | 服务启动、文件读取、模型或仿真器导入 |
| `agent/` | 通用决策协议、模型决策组件、角色的工具权限与结果格式 | 环境执行状态、记忆存储、凭据与传输、实验循环 |
| `context/` | 模型输入组装、图像布局、历史/示范渲染、缓存与上下文预算 | 记忆持久化、仿真状态修改 |
| `memory/` | definition、memory_in、management、memory_out、转换协议及记忆银行 | 命令解析、进程启动 |
| `detection/` | 状态检测、动作跟踪、IK 连续性检测、检测策略组合 | 完整实验调度、服务进程管理 |
| `intervention/` | 是否介入及采用什么策略的输入输出和决策管线 | benchmark 控制器、快照实现、分支实验循环 |
| `robot/` | 模型定义/加载、VLA/WAM 实现、动作表示转换、候选策略与抓取感知 | HTTP 服务端、benchmark 原生运动控制、工具 CLI |
| `benchmark/` | 原生环境创建、生命周期适配、codecs、observations、control、rendering、state | 策略服务编排、实验循环、CLI、依赖 runtime |
| `services/` | 服务/角色/会话、RPC 与模型网络协议、厂商连接器、策略服务端、服务错误分类 | benchmark 宿主中的回合和实验逻辑 |
| `tools/` | 模型可调用的观测、动作、恢复窗口和策略续跑能力，注册表及参数校验 | 通用 HTTP 客户端、CLI 输出、特权实验操作 |
| `utils/` | 文件路径、哈希、JSON/日志/YAML、数组序列化、PNG/图像编码、数值校验等通用函数 | benchmark 分支、抓取算法、MuJoCo 上下文、配额业务判断 |
| `config/` | 配置结构、配置读取/验证、任务与协议资源、配置到组件/参数的装配规则 | 运行过程产生的日志、模型权重 |
| `assets/` | 下载与校验资源的可复用操作 | 下载内容本身；资源存入项目 `data/` |
| `analysis/` | 实验记录的进度、统计、可视化与报告 | 模型调用或在线控制 |

根目录 `environment/` 仍负责依赖安装和兼容补丁，不是 Python 运行时业务层。`third_party/` 只提供模型与 benchmark 实现。

## 执行路径

```text
python -m openrsi / openrsi
  cli：解析命令与配置
    runtime：建立进程、服务宿主并运行 episode
      agent + context + memory：产生模型输入、决策与记忆
      detection + intervention：检测状态并决定是否介入
      tools：验证并分派模型可用能力
      services：本地/远程模型与 RPC 传输
      benchmark：原生观测、动作、渲染、快照和评分
        第三方 benchmark
```

运行编排使用 `core` 中的共同类型。所有层可以使用无业务依赖的 `utils`。`benchmark` 不导入 `runtime/services/cli/agent/intervention/robot/context/memory`；`services` 和 `tools` 不导入 `runtime/cli`；`utils` 不导入其他 OpenRSI 业务包。这些边界由 `tests/test_architecture.py` 检查，包括函数内的延迟导入。

外部模型和仿真器保持延迟加载：读取帮助或导入适配器不会创建模型或启动 GPU 仿真。RoboDojo 的原生 IsaacLab 参数在实际启动时加载。

## cli、tools、utils 如何配合

- `cli.tools_commands.model` 接收终端参数、调用 `ModelAPI.invoke()` 并输出结果。
- `tools.registry` 是模型能力清单；`ModelAPI` 验证参数，再经绑定的服务或 `services.json_rpc` 调用实现。Python 调用和 CLI 使用同一能力边界。
- `services.json_rpc` 负责传输，错误以异常返回，库函数不会调用 `sys.exit()`。
- PNG 写入在 `utils.image.png`，不是工具能力；`utils` 中也没有服务配额判断。
- `cli.tools_commands.harness` 是实验操作者入口，可调用特权编排/评分接口；这些接口没有加入模型工具注册表。

同一个 API 可以承担多个服务角色，角色与连接方式的解耦继续由 `services` 保持。工具和记忆通过显式协议转换，不假设某个模型厂商或 benchmark 的原始数据格式。

## 大模块的职责拆分

- `runtime.hosts` 组合原生观测/控制与 `runtime.recovery` 执行组件：benchmark 提供物理能力，runtime 管预算、策略续跑、计划执行与回退，intervention 管恢复计划规则。详见 [benchmark 职责说明](benchmark/README.md)。
- `benchmark.control.robocasa` 是低层控制 primitive；`robot.perception.grasp` 是抓取感知算法；它们都不属于通用 utils。
- `runtime.evaluation` 保留不同评估协议和采样语义；`runtime.recovery` 组织恢复与回放；`benchmark.state` 保存原生物理状态操作。
- `runtime.supervision/driver.sh` 保留现有成对监督实验算法，所有启动入口在 `cli/scripts/`，检测模块不再携带实验驱动脚本。
- RoboCasa 仅机械臂状态与包含移动底盘状态的观测协议分别命名，不因函数相似而混合。共享数组复制、随机种子、JSON 原子写入等实现已集中复用。

## 常用命令

```bash
python -m openrsi --help
python -m openrsi agent --config openrsi/config/agent.example.json --dry-run
python -m openrsi benchmark robotwin --smoke-test --output runs/smoke/robotwin
python -m openrsi benchmark robocasa --smoke-test --output runs/smoke/robocasa
python -m openrsi icl align_blocks --shots 0 --provider codex --dry-run
python -m openrsi tools --help
python -m openrsi serve --help
python -m openrsi memory --help
python -m openrsi assets --help
python -m openrsi analysis --help
```

`openrsi run/policy/judge/summary` 顶层命令继续可用。旧的 Python 模块执行路径和 shell 文件路径已迁移，不保留空转发文件；项目内代码、配置、测试和文档使用新地址。全文件及函数清单、迁移映射和验证结果保存在项目 `runs/architecture-review/2026-10-30/`，其中 `inventory.json` 包含每个函数的签名、职责说明、调用和所在行号。

## 监督运行

`python -m openrsi supervise pi05 OpenSingleDoor:0:0 --preflight` 检查监督运行所需资源。`supervise` 把策略持续执行、窗口筛查、VLM 确认、有限修复和修复后验证组合起来；支持同步与有界异步方式。RoboCasa/RoboTwin 的模块对应、服务准备、记忆用法与验证范围见 [监督流程说明](runtime/supervision/README.md)。RoboDojo 使用 `serve robodojo --rollout supervised`，启动与实测案例见 [RoboDojo 监督运行](runtime/supervision/NATIVE.md)。实现参考 Spotter，运行不依赖它的代码目录。

## 通用 Agent 与能力调用

`agent` 返回工具请求或结构化结果，`runtime.agent_loop` 负责执行与反馈。直接动作、机器人原语和有控制步上限的 VLA 委托通过同一能力注册表调用，并写入共同的记忆单元。检测与干预是可配置角色，可分别绑定 Qwen 和 GPT。具体接口、运行示例、迁移边界和验证范围见 [Agent 说明](agent/README.md)。原生 RoboDojo ICL 策略位于 `runtime/icl/`，继续保留旧实验的特殊输入输出语义。

CLI 的职责、命令映射与启动兼容范围见 [cli/README.md](cli/README.md)。

配置驱动的启动方式见 [config/launch/README.md](config/launch/README.md)：默认值与运行方案属于 config，CLI 保留语法、校验与分发。
