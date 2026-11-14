<div align="center">

<h1>OpenRSI</h1>
<p><strong>面向机器人自我改进研究的可扩展框架</strong></p>
<p>Composable workflows · Reusable algorithms · Reproducible experiments</p>

<p>
  <a href="#快速上手">快速上手</a> ·
  <a href="#架构">架构</a> ·
  <a href="#支持范围">功能与支持</a> ·
  <a href="#文档导航">文档</a>
</p>

</div>

OpenRSI 将方法流程、算法组件、模型与仿真接口、实验记录分开，让研究者在同一套基础设施上构建、运行和比较 RSI 方法：机器人怎样使用记忆、何时请求监督、如何从执行反馈中提炼经验，以及这些经验能否改善后续任务。

## 架构

![OpenRSI 架构：四个核心子系统、机器人能力和共享运行设施](docs/figures/openrsi-architecture.svg)

一级目录按完整能力子系统组织，子系统内部保留可替换算法、接口和执行机制。图表示职责组合，不是 Python 导入图；并不承诺所有方法和 benchmark 可以任意组合。[PDF](docs/figures/openrsi-architecture.pdf) · [PNG](docs/figures/openrsi-architecture.png) · [绘图源码](docs/figures/render_architecture.py)

| 子系统 | 职责 | 典型扩展 |
| --- | --- | --- |
| `orchestration/` | 工作流、Agent 协作、监督接管、探索与测试 | 调整恢复顺序、角色协作和实验阶段 |
| `memory/` | 记忆、知识和模型上下文 | 历史采样、经验检索、提炼与版本管理 |
| `execution/` | 动作、策略、代码和 Skill 执行 | 持久代码会话、执行预算和真实回执 |
| `evaluation/` | 检测、验证、记录分析与实验评估 | 失败检测、配对比较和运行开销分析 |
| `robotics/` | 公共感知与运动控制 | 多视角定位、IK 和控制算法 |

`methods/` 通过共享模板配置可选组件，并保存方法独有算法；`runtime/` 提供共享资源、环境宿主与记录设施；`integrations/` 接入模型和 benchmark。`core/` 定义公共契约，`config/`、`cli/`、`ui/` 提供实验入口。

Campaign 管理独立尝试、知识冻结与测试；Exploration 管理尝试、评分、提炼与发布。学习功能由这些流程与知识/执行/评估子系统协作完成。详见[代码架构](openrsi/README.md)与[研究流程](docs/research-workflows.md)。

## 快速上手

### 1. 安装框架

```bash
git clone --depth 1 -b user/xzx/openrsi_v0.4 https://github.com/MichaelGaoZT/OpenRSI.git
cd OpenRSI
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[runtime]'
python -m openrsi --help
```

框架要求 Python ≥ 3.10。这一步安装 CLI 和运行基础依赖；仿真与模型使用各自环境。RoboDojo 的推荐部署为独立 Python 3.11 / Isaac Sim 5.1，RoboCasa、RoboTwin 等也需准备对应依赖与资产，见[环境安装](environment/README.md)。

### 2. 预览一条 LLM 直控实验

```bash
python -m openrsi launch \
  --config openrsi/config/launch/icl_anchored.yaml --dry-run
```

示例运行 RoboDojo `align_blocks`，使用 Codex、`xhigh` 推理等级、时间采样记忆（`memory_capacity: 25` 为容量，不是采样步间隔），每轮最多执行 10 步。可以编辑 YAML 中的任务、模型、记忆和预算。

`launch --dry-run` 只校验启动配置并展示命令，不调用模型或启动仿真，也不证明外部资源已就绪。真实运行前需要安装仿真依赖、下载任务资产，并配置示例要求的本机 Codex 登录；其他模型服务的接入方式见[服务指南](openrsi/runtime/services/README.md)。

资源准备好后，去掉 `--dry-run`：

```bash
python -m openrsi launch \
  --config openrsi/config/launch/icl_anchored.yaml
```

### 3. 查看过程与结果

推理服务复用与八方法成对吞吐评估可选用 [RoboScope-Kit 加速接入](docs/inference-acceleration.md)：
`openrsi evaluate acceleration --config <config.json> --dry-run` 检查配置，去掉
`--dry-run` 启动串行独立服务与共享服务/并发仿真的对照。报告同时保留任务评分、执行错误、
模型加载和推理耗时；这是运行层加速，不改变模型精度或各方法的决策流程。
可追加 `--acceleration on` 仅运行加速组，或 `--acceleration off` 仅运行串行独立服务组；
配置文件也支持顶层 `"acceleration": "on"` / `"off"`，命令行优先。
不指定时保持 `compare` 双组对照。使用 `--output <新目录>` 保存不同模式的结果；
单组运行不计算加速倍率，关闭加速仍使用该评测入口的 Kit 依赖。

在另一个终端启动界面：

```bash
python -m openrsi ui runs
```

打开 <http://127.0.0.1:8765>，查看 **LLM / Policy / Benchmark / Runtime** 四类交互、工具反馈、观测图像和已保存视频。画面随记录更新，不是连续视频直播；关闭界面不会停止实验。任务是否成功以 benchmark 原生评分为准。

### 4. 选择其他流程

| 想运行什么 | 入口与准备 |
| --- | --- |
| LLM 规划并调用 VLA/WAM | [原生工具运行指南](docs/native-tool-setup.md)：准备策略权重与模型服务，配置感知、动作和策略工具 |
| 策略执行 + LLM 监督和干预 | [RoboDojo 监督指南](openrsi/orchestration/supervision/NATIVE.md)：分别启动策略服务与仿真，配置筛查和判定角色 |
| Python cells 控制机器人 | [HexaShell](docs/hexashell.md) · [PyRUA-Lean](docs/pyrualean.md)：按方法配置感知、工具和独立运行环境 |
| 多次尝试、经验提炼与独立测试 | [研究流程](docs/research-workflows.md)：分别选择外层流程、内层方法和知识协议 |
| 只检查 benchmark 是否能启动 | [Benchmark 指南](openrsi/integrations/benchmarks/README.md)：先验证场景、观测与动作接口 |

不同方法对工具和运行上下文有不同要求，不能只替换方法名或 benchmark 名就假定全部组合可运行。

## 支持范围

默认从空 Memory 和空 Skill 库开始；历史经验需要显式提供或在运行中生成。模型权重、仿真器和任务资产单独安装。当前接入八个参考方案的不同部分，完整复现范围按下方验收说明判断。

### Benchmark 与模型接口

| Benchmark | 当前接入 | 已有验证范围 |
| --- | --- | --- |
| **RoboDojo** | LLM 直控、原语/代码控制、Pi0.5 / OpenWAM 适配、监督与干预 | 已有直控、策略委托和监督真实轨迹；覆盖不等于所有任务通过 |
| **RoboCasa v0.2** | 环境、控制、评分、Pi0.5 适配与监督入口 | 场景启动、RGB 观测和基本动作 |
| **RoboTwin** | 环境、控制、评分、Pi0.5 适配与监督入口 | 场景启动、RGB 观测和基本动作 |
| **LIBERO** | 环境生命周期、7D OSC 控制、双相机观测与数据导出 | spatial task 0 的启动与真实控制 |
| **LIBERO-PRO** | 官方 Pi0.5、感知/OSC 原语、分层经验读取 | [沙拉酱入篮](docs/libero-pro-validation-20261102.md)单条混合控制轨迹成功 |

LLM/VLM 可通过 Responses、Chat Completions 兼容服务、本机 Codex 或文件中转接入；本地模型通过加载器和独立策略服务接入，也支持 RPC。规划、筛查和干预角色可以使用不同模型或共用服务。权重必须匹配 benchmark、机器人和动作定义；各入口的配置覆盖范围见[详细支持表](docs/capabilities.md)。

### 功能与 TODO

✅ 已实现　🟡 部分实现　⬜ 待完成。状态描述代码覆盖；真实模型验证、跨任务效果与论文复现另行验收。

| 功能 | 状态 | 当前能力与下一步 |
| --- | :---: | --- |
| LLM 直接生成动作 / 调用原语 | ✅ | 观测、决策、动作校验、执行回执闭环；已有 RoboDojo 实跑 |
| LLM 调用 VLA/WAM | ✅ | 通过 `policy.run` 等能力委托子任务、读取结果再规划；Pi0.5 已实跑 |
| VLA/WAM 自主执行 | ✅ | 策略观测与动作循环；OpenWAM 等适配仍需补齐任务验证 |
| LLM 监督与直接干预 | ✅ | 窗口筛查、专家升级、原语修复、交回与复核；已有真实干预案例 |
| LLM 监督 LLM / 委托 WAM 干预 | 🟡 | 部分契约和委托能力已具备，后台监督与原生窗口修复分支尚未全部接通 |
| 单轨迹 Memory + ICL | ✅ | 完整历史、时间采样、示范上下文；检索不删除原始交互记录 |
| 跨任务 Memory / Skill | 🟡 | 经验检索、发布、相对配方、知识冻结与读取；晋升机制和迁移收益待评测 |
| 持久计划与 Python cells | ✅ | 活动计划状态、跨轮变量、工具执行与反馈；权限和可用原语依方法配置 |
| 外层改进流程 | 🟡 | 多次尝试、反思发布、配置驱动跨场景与独立测试；方法专用协议仍有缺口 |
| 方法与组件扩展 | ✅ | Workflow 注册、算法替换、模型角色绑定；任意入口的配置互通尚未完成 |
| 统一记录与实时 UI | ✅ | 一次调用一个 JSON，图像/数组独立保存，四类日志共用读取器 |
| 三类训练数据导出 | ✅ | VLM 蒸馏（ShareGPT）、原任务策略与模型子任务指令策略（LeRobot v3）；按真实交互、委托和执行证据筛选 |
| 自动恢复整个运行 | ⬜ | 计划快照不等于恢复模型会话、仿真状态与执行位置 |
| 自动对照与完整复现评测 | 🟡 | 已有功能验收基线与部分真实 case；多任务、多种子和八方案完整验收待补齐 |

完整细分、已有证据和未实现项见[功能支持与验证范围](docs/capabilities.md)。当前检查范围和结果见 [v0.5 检查记录](docs/v0.5-audit.md)。单元、集成和浏览器测试不等于重新跑过真实模型和仿真任务。

### 八个参考方案

方法名用于标识参考流程与配置，共用能力按功能归入框架。下面列出研究入口，不将部分接入标为完整复现。

| 参考方案 | 在 OpenRSI 中关注的能力 | 指南 / 待完善范围 |
| --- | --- | --- |
| **RoboICL** | 示范、在线历史、时间采样与增量动作闭环 | [Memory 与具体输入案例](openrsi/memory/README.md)；论文的门控复用等变体另行验收 |
| **Spotter** | 窗口监督、风险升级、修复与复核 | [监督实验](openrsi/orchestration/supervision/EXPERIMENTS.md)；学习教训的完整链路仍需验收 |
| **RPent / Harness VLA** | 经验指导的原语与 VLA 组合、经验发布和配方重放 | [规划与探索](docs/memory-guided-exploration.md)；候选选择、重试分支与跨任务效果待补齐 |
| **RoboProbe** | 末端目标规划、近期图像历史、拒绝与到达反馈 | [运动规划](docs/roboprobe-integration.md)；框架的关节模式不等同论文主方法 |
| **HexaShell** | 持久代码会话、机器人 API、感知与执行反馈 | [方法指南](docs/hexashell.md)；技能审阅链和跨环境对照待验收 |
| **PyRUA-Lean** | cell 内循环、选择性观测、感知与运动原语、可选 `pi0_pick` 策略委托 | [方法指南](docs/pyrualean.md)；离线自进化与 Coder 训练未完整迁入 |
| **EMERGE** | VLA 子目标委托、独立验证、恢复、持久计划与候选评估接口 | [接入边界](docs/emerge-embodied-evo.md)；原版计划语义及世界模型评分链待完善 |
| **EmbodiedEvo** | 代码执行、Skills/Lessons、冻结与独立测试 | [研究流程](docs/research-workflows.md)；原版 reset、测试场景采样等协议未接齐 |

逐项要求、最小 case 和通过条件以[论文功能验收基线](docs/rsi-paper-acceptance.md)为准。模型不同、参数不同或流程变体的结果需分别报告。

## 实验产物

| 保存内容 | 默认位置 | 用途 |
| --- | --- | --- |
| 配置、原生结果、四类交互 JSON 与图像附件 | `runs/<实验>/<运行>/` | 实时查看、定位问题、核对模型实际输入输出和动作 |
| 多相机预览视频 | 运行目录中的 `media/` | UI 播放与展示；机器人训练保留各相机原片 |
| 经验、Skill、配方与知识快照 | 运行产物或 Campaign 知识目录 | 显式发布、冻结与后续读取 |
| VLM / 机器人训练集合 | `data/datasets/default/`，可配置 | 统一索引模型蒸馏、原任务策略、模型指令策略三类数据；独立于原日志 |

默认保留日志并导出符合条件的训练数据。未执行动作、上下文不完整和框架自动保持等情况按规则筛选；真实失败任务也可能产生有效对话，数据有效不等于成功示范。详见[记录格式](openrsi/runtime/RECORDING.md)与[训练数据](openrsi/runtime/DATASETS.md)。

## 文档导航

完整索引见 [文档入口](docs/README.md)，旧架构审查位于 `docs/archive/`。

| 想了解什么 | 文档 |
| --- | --- |
| 安装、仿真依赖与资源准备 | [环境指南](environment/README.md) |
| YAML 配置、CLI 与启动预览 | [配置与启动](openrsi/config/launch/README.md) · [CLI](openrsi/cli/README.md) |
| 目录职责与架构边界 | [代码架构](openrsi/README.md) · [功能组合](docs/functional-composition.md) |
| 自定义流程和可复用算法 | [Methods](openrsi/methods/README.md) · [子系统架构](openrsi/README.md) |
| Agent 原语、动作与策略委托 | [Agent 指南](openrsi/orchestration/agents/README.md) |
| 记忆输入、选择与完整拼接案例 | [Memory 指南](openrsi/memory/README.md) |
| 跨场景尝试、经验冻结与独立测试 | [研究流程](docs/research-workflows.md) |
| 模型、benchmark 与服务角色 | [接入层](openrsi/integrations/README.md) · [服务配置](openrsi/runtime/services/README.md) |
| 记录、训练数据与实时界面 | [记录](openrsi/runtime/RECORDING.md) · [数据集](openrsi/runtime/DATASETS.md) · [UI](openrsi/ui/README.md) |
| 支持程度、最小验收与实测 | [详细支持表](docs/capabilities.md) · [用户工作流](docs/rsi-workflow-acceptance.md) · [共用能力验收](docs/common-capabilities-validation-20261105.md) |
| 八篇论文的功能和复现标准 | [论文验收基线](docs/rsi-paper-acceptance.md) · [功能矩阵](docs/rsi-feature-validation-matrix.md) |
| 直控/监督的输入输出与视频 | [案例与演示](docs/scissors-supervision-and-icl.md) |
| 项目计划、经验与先验边界 | [设计与计划](docs/openrsi-design-and-roadmap.md) · [经验边界](docs/experience-boundary.md) |

## 来源与许可证

第三方模型、benchmark 以及迁入代码的许可证和来源声明保留在 [licenses/](licenses)，文件级映射见[集成来源索引](licenses/integration-sources.json)。使用或修改相关代码时应保留原有版权、许可证及 NOTICE，并遵循对应依赖的条款；OpenRSI 的统一接口不改变第三方许可。

## 开发自己的方法

每个参考方法的设置、入口和模块组合说明位于 [methods/](openrsi/methods/README.md)。

```bash
python -m openrsi methods list
python -m openrsi methods create my_method
python -m openrsi methods run my_method --dry-run
```

在 `settings.yaml` 中选择组件，在 `runtime.yaml` 中设置模型服务和任务。已有能力足够时无需编写 Python；方法独有算法可以添加到本目录的 `memory.py`、`workflow.py` 等文件，并通过配置中的工厂路径接入。代码写法与检查命令见 [开发规范](CONTRIBUTING.md)。
