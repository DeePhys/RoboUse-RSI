# OpenRSI 代码架构

OpenRSI 将可复用算法、流程方法、运行机制和外部系统适配分开。新增记忆算法不需要修改仿真接口；改变监督流程不需要重新实现模型连接与执行记账。

![OpenRSI 架构](../docs/figures/openrsi-architecture.svg)

图中展示运行协作与数据流；Python 导入边界见下文。外层 Campaign / Exploration 按需启用，UI 只读取实验记录。[PDF](../docs/figures/openrsi-architecture.pdf) · [PNG](../docs/figures/openrsi-architecture.png)

```text
openrsi/
├── components/     算法组件：agent、memory、context、detection、intervention、tools
│   ├── actions/    动作转换、候选请求与选择
│   ├── perception/ 抓取感知
│   └── planning/   活动计划状态与分支
├── methods/        流程编排、升级规则、方法注册
├── integrations/   外部接入：benchmarks、models、providers、transport
├── runtime/        执行、预算、并发、服务生命周期、证据记录
├── core/           共同数据类型、组件/服务/流程契约
├── config/         配置读取、验证、默认值和运行方案
├── cli/            参数解析与命令分发
├── analysis/       记录的增量读取、统计、可视化与报告
├── ui/             本地实验界面：四类日志、详情、附件和视频
├── assets/         资源下载和校验
└── utils/          无业务依赖的基础函数
```

## 四个主要边界

| 层 | 负责什么 | 扩展示例 |
| --- | --- | --- |
| `components` | 单次计算或状态操作：决策、记忆写入/检索、上下文组装、检测、干预计划、能力校验 | 新增记忆压缩算法、检测器、动作原语 |
| `methods` | 组件和执行操作如何组合、何时调用 | 调整筛查频率、连续风险升级规则、修复后验证顺序 |
| `runtime` | 运行所需的机制与资源：执行权、预算、取消、进程、并发、服务会话、真实反馈 | 让不同流程共用执行器和记录方式 |
| `integrations` | 把模型、API、RPC、benchmark 的原生协议转换为框架可调用接口 | 接入新模型服务或仿真器 |

`components` 和 `methods` 不导入 `runtime` 或 `integrations`；它们使用 `core` 契约和注入的能力。`integrations` 不导入 `runtime`、`methods` 或 CLI；边界转换可复用组件中的纯校验/转换函数。Runtime 装配这些层。`core`、`utils` 不导入业务层。约束由 [架构测试](../tests/test_architecture.py) 检查，包括函数内导入。

## 实际运行路径

```text
CLI + 配置
  → Runtime：装配服务、环境、组件和方法
  → Method：决定下一次操作
  → Runtime：校验权限与预算，执行该操作
      → Component：生成决策/查询记忆/判断状态
      → Integration：调用模型或仿真环境
  → Runtime：记录真实回执，更新记忆
  → Method：决定继续、升级、验证或结束
```

例如，同一个 Agent 工作流既能执行 `robot.execute_chunk`，也能调用动作原语或 `policy.run`。差别由注册的能力和角色绑定决定。窗口监督工作流可独立配置是否筛查、筛查频率和是否验证修复；具体连接、异步线程与环境执行仍由 Runtime 管理。

流程类通过 `context_kind` 声明所需接口，并在 `run(context)` 中用循环、分支和状态组织操作。Runtime 调用 `workflow.run(self)`，方法再通过接口请求执行。此处 `context` 是执行能力对象；模型输入由 `components/context` 组织。逐文件说明见 [Methods 指南](methods/README.md#当前文件与流程)。

## 服务的契约、生命周期与连接

| 位置 | 内容 |
| --- | --- |
| `core/services.py` | ServiceSpec、RoleBinding、CallContext、AdapterRegistry 等共同契约 |
| `runtime/services/` | 服务启动/关闭、角色路由、会话独占、线程约束、本地对象装配 |
| `integrations/providers/` | Chat、Responses、Codex、Qwen 等模型服务接入 |
| `integrations/models/` | 模型加载、观测转换、策略服务端和本地进程适配 |
| `integrations/transport/` | HTTP RPC、JSON RPC、策略传输协议 |
| `integrations/benchmarks/` | RoboDojo、RoboCasa、RoboTwin、LIBERO-PRO 的环境、观测、控制、渲染和状态适配 |

同一个服务仍能承担多个角色，例如规划与监控共用一个模型，各角色独立设置 profile 和会话。

## 迁移与使用

CLI 命令和已有配置文件路径保持可用，例如：

```bash
python -m openrsi --help
python -m openrsi agent --config openrsi/config/agent.example.json --dry-run
python -m openrsi launch --config openrsi/config/launch/icl_anchored.yaml --dry-run
python -m openrsi benchmark robocasa --smoke-test --output runs/smoke/robocasa
```

Python 导入路径已迁移，不保留旧包的转发入口：

| 原位置 | 新位置 |
| --- | --- |
| `agent/context/memory/detection/intervention/tools` | `components/` 下的对应包 |
| `robot/actions.py`、`action_chunks.py`、`candidates.py` | `components/actions/` |
| `robot/perception` | `components/perception/` |
| `robot/model.py` | `core/policy.py` |
| `robot/models`、`robot/loading.py` | `integrations/models/` |
| `benchmark` | `integrations/benchmarks/` |
| `memory/protocols/robodojo` | `integrations/benchmarks/references/robodojo/` |
| `services` | 按上表分至共享契约、Runtime 与具体适配器 |

Python 原语调用使用 `ModelAPI(service=...)`；直接连接远程原语服务使用 `integrations.transport.tools.connect_tools(endpoint)`。`PipelineConfig.build_services()` 改为 `runtime.services.assembly.build_services(config)`。

当前提供 `agent`、`episode`、`window_supervision`、`exploration`、`campaign` 等可替换工作流，处理工具决策、动作策略检查、窗口监督、经验更新及跨场景知识迁移。RoboDojo ICL 的专用观测/动作协议、调用预算与证据归档仍由 `runtime/icl/` 组装；成对监督实验仍由 `runtime/supervision/driver.sh` 执行。它们继续复用通用记忆、上下文、检测与接口，没有独立论文方法包。不能只换 benchmark 名称就假设所有协议互通。

`exploration` 已实现“尝试—真实评分—经验提炼—发布—再尝试”，相对 Skill 配方生成与重放也已有实现和 RoboDojo 流程验证。`campaign` 已提供配置驱动的跨场景队列、知识冻结与独立测试；自适应场景选择、迁移效果和自动对照评测仍待验证或实现。当前没有独立的 experiments 或 skills 顶层模块：实验启动归 Runtime，方案归 config，结果归 runs，流程策略归 methods。

运动规划能力按现有分层接入：`methods/workflows/motion_planning.py` 决定观察、规划、执行的循环；`components/agent/motion_planning` 编译关节目标或末端路径；`integrations` 提供模型通信和原生规划器；`runtime/motion_planning` 使用公共动作类型、RoboDojo codec 和统一实验记录器。启动使用 `evaluate motion`，参数与来源见 [运动规划接入](../docs/roboprobe-integration.md)。

## 进一步阅读

| 内容 | 文档 |
| --- | --- |
| 如何增加流程方法 | [Methods 指南](methods/README.md) |
| 组件的职责与扩展位置 | [Components 指南](components/README.md) |
| 模型和环境接口 | [Integrations 指南](integrations/README.md) |
| 执行与资源管理 | [Runtime 指南](runtime/README.md) |
| Agent、原语与策略委托 | [Agent 指南](components/agent/README.md) |
| 记忆输入、选择、拼接与实际案例 | [Memory 指南](components/memory/README.md) |
| 服务绑定 | [Services 指南](runtime/services/README.md) |
| 共享类型与执行契约 | [Core 指南](core/README.md) |
| 命令入口与参数分发 | [CLI 指南](cli/README.md) |
| 实验输出、四类交互日志与附件 | [实验记录格式](runtime/RECORDING.md) |
| 运行中的日志、调用详情与媒体查看 | [实时实验界面](ui/README.md) |
| 已保存轨迹的统计和可视化 | [Analysis 指南](analysis/README.md) |
| 基础函数与工具边界 | [Utils 指南](utils/README.md) |
| YAML 启动方案 | [配置与启动](config/launch/README.md) |

实时界面通过 `analysis` 读取 Runtime 写入的实验记录，既不反向依赖执行层，也不启动模型或仿真。`cli` 启动本地 HTTP 服务；关闭 UI 不影响正在运行的实验。

外层与内层的连接、持久计划及想象服务接口见[研究流程](../docs/research-workflows.md)。Campaign 是外层方法及 Runtime 上下文，继续复用现有层次，不新增 experiments 顶层包。
