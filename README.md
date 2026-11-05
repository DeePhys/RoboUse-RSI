# OpenRSI

OpenRSI 是一个配置驱动的机器人运行框架。运行时根据 benchmark、policy、检测器和干预策略等设置组合不同执行逻辑。

## 调用关系

`cli` 负责参数和命令，`runtime` 组织运行，`agent/context/memory/detection/intervention` 承载领域逻辑；
`benchmark` 和 `robot` 接入原生仿真与模型，`services` 管通信和角色，`tools` 提供模型可用能力。
共同类型位于 `core`，无业务依赖的辅助函数位于 `utils`。

完整职责表、依赖规则和命令示例见 [代码架构说明](openrsi/README.md)。
模型与 benchmark 的加载接口由 OpenRSI 实现，第三方库提供原生模型和 benchmark，运行代码不依赖特定论文仓库。

## 运行

```bash
cp openrsi/config/env.sh.example openrsi/config/env.sh

python3 -m openrsi.cli.main run pi05 --dry-run
python3 -m openrsi.cli.main policy pi05 --dry-run
python3 -m openrsi.cli.main judge --dry-run
```

实际运行时，`openrsi/cli/scripts/run.sh` 根据 `openrsi/config/env.sh` 和命令参数选择模型、Python 环境、模拟器、检测及干预逻辑。原有 shell 流程提供 `pi05`、`cosmos` 和 `robotwin`；`icl` 由 Python runtime 启动自有策略和 benchmark 适配器。

## 基本 ICL 与记忆策略

通用方法名是 `icl`，默认使用完整历史，不采样、不生成 GAP。需要固定锚点采样时，
显式选择 `memory.strategy=anchored`；两者共用相同的 `MemoryUnit` 和转换协议。

```bash
python -m openrsi.cli.main run --config openrsi/config/profiles/icl_only.json --dry-run
python -m openrsi.cli.main run --config openrsi/config/profiles/icl_anchored.json --dry-run
python -m openrsi.cli.main run icl align_blocks --shots 0 --dry-run
python -m openrsi.cli.main run icl align_blocks --shots 0 --memory-strategy anchored --dry-run
```

当前可执行的 ICL 仿真入口使用下述自有适配器和共享 benchmark，其环境、数据和 API 预检要求保持有效。
原生 Python 接口为 `ICLContextStrategy`、`InteractionMemory`（完整历史）和
`AnchoredInteractionMemory`（锚点/GAP）。完整模式受模型上下文预算约束，超限不会自动采样。

## ICL 执行链与目录职责

ICL 的对话、上下文、记忆、动作转换、预算、反馈和编排现由 OpenRSI 自己实现。
运行代码不导入或启动 `third_party/RoboICL`，也不读取其中的配置。
迁入算法保留 MIT 许可和来源说明；论文来源说明、历史数据格式及旧实验日志中的名称不代表运行依赖。

| 层 | 文件与职责 |
| --- | --- |
| `cli` | 全部命令解析、路由和 shell 启动入口 |
| `core` | 共同数据类型及 Agent / EnvironmentCodec 协议 |
| `runtime` | ICL 进程生命周期、episode、服务宿主、评估、恢复和监督实验 |
| `services` | 服务/角色/会话、RPC、模型连接器、厂商 API 与模型服务端 |
| `agent / context / memory` | 决策、模型上下文、基本记忆单元与 full/anchor 检索 |
| `robot` | 模型加载、VLA/WAM、动作转换、候选策略和抓取感知 |
| `benchmark` | 原生环境、codecs、观测、控制、渲染、快照及评分边界 |
| `detection / intervention` | 状态判断与介入决策 |
| `tools` | 共享注册表和校验的模型可调用能力 |
| `utils` | 通用路径、哈希、序列化、图像编码、日志、数值校验 |
| 根目录 [`environment`](environment/README.md) | 依赖安装、快照与兼容补丁 |


检测模块统一使用 `DetectionInput / DetectionOutput`。输出的 `detected` 表示是否检测到目标，
`category` 表示检测类别，`label` 表示具体标签，另有置信度、原因与证据。
当前 screener/VLM 返回 `category="failure"`；动作跟踪检测保留自己的数值回执。
这个接口也可承载进度、完成状态等检测结果，但这些新的检测算法尚未实现。
检测报告事实与判断，`MonitorPipeline` 选择响应建议，`intervention` 执行干预。
配置中的 `monitor` 继续表示运行时监控角色，与 `detection` 模块职责对应。

`runtime` 是编排层，`services` 是服务接口层，RPC 是服务层的一种传输。
同进程对象、HTTP API、本地模型子进程都可成为服务；planner、monitor、vla 是使用服务的角色。
环境服务宿主位于 `runtime/hosts`，原生观测和控制位于 `benchmark`，启动参数入口位于 `cli`。

```text
runtime.icl_run
  ├─ services.icl_policy → agent.ICLAgent
  │    ├─ context + memory → 请求
  │    ├─ services.planner → Codex / Responses API / 注入的 planner RoleClient
  │    └─ robot.actions → 已验证的动作列表
  └─ runtime.hosts.robodojo → benchmark.loading → RoboDojo 环境
       └─ runtime.icl_rollout + service_rollout
            observe → policy RPC → 逐条 execute → 实际反馈 → memory → 下一轮
```

benchmark 负责物理仿真、IK 求解及评分；OpenRSI 决定何时请求模型、怎样使用记忆、
怎样验证模型输出，以及怎样处理执行中断。终止时只记录真正执行的前缀，不把预测当执行事实。

### 启动与验证

共享 benchmark/仿真源码锁在 `openrsi/config/benchmark-dependencies.json`，
`environment/setup-benchmarks.py` 校验 `third_party/RoboDojo` 及其 IsaacLab/cuRobo；不再创建复现专用 checkout。旧锁备份保存在 `runs/interface-migration/`。
RoboDojo 的 OpenRSI 接口补丁位于 `environment/patches/robodojo-openrsi-services.patch`。
第三方运行依赖只涉及 benchmark、仿真/IK 库和模型。未注册的框架不能作为策略后端。

```bash
python environment/setup-benchmarks.py
# 无模型调用：检查现有资产并显示命令
python -m openrsi.cli.main run icl align_blocks --shots 0 --dry-run
# 当前机器：一次 align_blocks，xhigh，anchor 记忆，预测/执行窗口 10
bash openrsi/cli/scripts/run_robodojo.sh 10
# 回归测试
python -m pytest tests -q
```

RoboDojo/ICL 便捷脚本默认使用项目 `.venv`。RoboTwin 与 RoboCasa v0.2 的原生依赖存在版本冲突，`benchmark.main` 优先选用已安装的 `.venvs/robotwin`、`.venvs/robocasa`；环境变量仍可显式覆盖解释器。模型与仿真可分进程。模型权重位于 `data/checkpoints/`，任务资产位于 `data/robodojo/`，资源缓存位于 `data/robodojo-assets-cache/`；目录说明见 [data/README.md](data/README.md)。
新 API 默认配置指向官方 OpenAI Responses，使用环境变量 `ASTRA_API_KEY`；Codex 路径使用本机登录，
不需要 API 密钥。默认 `--memory-strategy full`，显式 `anchored` 才进行 anchor/GAP 选择。
`--shots 1` 会使用 one-shot 配置，并要求匹配任务、窗口及内容哈希的示范包；缺失时明确报错。
示范构建入口为 `python -m openrsi.cli.main memory reference --help`。

`--dry-run` 会验证已经存在的依赖/资产，不启动模型或仿真。`--capture-only` 启动场景并验证相机，
不调用模型。新运行保存 `run.json`、`harness.json`、`status.json`、`result.json` 及服务审计日志。
运行退出不等于任务成功，评分来自 benchmark 的结果文件。

此前迁移曾用原实验相同 Python/NumPy 环境离线回放成功轨迹：14 轮完整请求、135 个执行目标和 14 份回执逐项一致。
当时也完成过真实 RoboDojo 相机预检；这不是当前共享环境重构后的新仿真结果。回放工具为 `python -m openrsi.cli.main replay --help`；
它不重新运行物理仿真，也不证明新一轮模型评分或完整论文结果。

安装与资产范围见 [环境说明](environment/README.md)。可以通过自有 benchmark 接口执行不调用模型的真实启动检查：

```bash
.venv/bin/python -m openrsi.cli.main benchmark robotwin --smoke-test --output runs/smoke/robotwin
.venv/bin/python -m openrsi.cli.main benchmark robocasa --smoke-test --output runs/smoke/robocasa
```

该检查创建官方任务、reset、读取 RGB 并执行 3 个保持控制动作，保存截图与 `result.json`；不是任务成功率评测。

统一服务用法见 [服务层说明](openrsi/services/README.md)。通用 `EpisodeRunner.from_services()`
与 ICL 专用闭环是两个显式入口；当前 ICL CLI 尚不接收任意 services/bindings 配置，
Python 调用可向 `ICLAgent` 注入 planner RoleClient。CLI 对不支持的配置明确报错。

## 统一模型与 benchmark 接口

模型统一为 `reset()`、`update_obs(obs)`、`get_action()`、`close()`；批量能力通过
`update_obs_batch/get_action_batch` 显式实现，不支持时明确报错。注册表声明支持的 benchmark
和数据格式，统一生命周期不会把 RoboCasa 的控制向量自动变成 RoboDojo 的双臂位姿。

| 模型注册名 | 实现与适用范围 |
| --- | --- |
| `icl` | OpenRSI agent；RoboDojo；规划 API 与 memory 策略独立配置 |
| `pi05` | LeRobot Pi0.5；RoboCasa 移动底座 16 维状态契约 |
| `pi05_openpi` | OpenPI Pi0.5；RoboDojo 原生状态/动作契约 |
| `openwam` | OpenWAM 原生模型；RoboDojo 双 X5，保留世界/基座坐标转换 |
| `robotwin_pi05` | RoboTwin 的 Pi0.5 模型适配；14 维关节动作 |

`benchmark.loading.load_benchmark()` 返回统一的 `BenchmarkSession`：
`reset/observe/execute/is_done/result/close`。RoboCasa 调用原生 `robosuite.make`，
RoboDojo 调用 `create_eval_env`，RoboTwin 创建任务类；渲染与执行限制在创建环境的线程。
RoboDojo 的 SimulationApp 必须先启动，CLI 已负责这一顺序。

```bash
# 展示契约，不加载权重
.venv/bin/python -m openrsi.cli.main policy --config openrsi/config/models/pi05_robocasa.example.json --dry-run
# 修改示例中的权重路径后，去掉 --dry-run 启动统一 policy 服务
# 基础 ICL（默认 full）；需要 GAP 才指定 anchored
.venv/bin/python -m openrsi.cli.main run icl align_blocks --shots 0 --memory-strategy anchored --memory-capacity 25 --dry-run
```

`services` 的 `local_policy` 负责启动注册模型，`policy_rpc` 连接同一接口的远程服务，
`benchmark` 加载三种环境。示例见 `openrsi/config/services.local.example.json`；
调用方用 `parse_services` 与 `ServiceRuntime` 注册，再通过角色调用。
现有 Cosmos 二进制与 OpenPI WebSocket 客户端继续兼容；Pi0.5 服务的模型加载已走同一注册表。
模型 API、planner/monitor/vla 角色仍解耦，共享服务时受会话所有权约束。

RoboICL 没有单独方法入口。其相关机制由 ICL、示范配置、full/anchor 记忆和动作反馈组合表达。
来源许可证与参考数据出处保留；方法组合一致不等于已验证相同模型、仿真版本下的论文评分。

资源工具：`python -m openrsi.cli.main assets models`、`python -m openrsi.cli.main assets robodojo`。
记录分析：`python -m openrsi.analysis.status RUN_BATCH`、`python -m openrsi.analysis.summarize RUN_BATCH`、
`python -m openrsi.analysis.visualize RUN_BATCH`。这些工具导入时不会下载或修改结果。

## Submodule

普通 `git clone` 不会下载第三方项目。按需初始化：

```bash
git submodule update --init third_party/RPent
```

初始化当前登记的全部依赖：

```bash
git submodule update --init
```
