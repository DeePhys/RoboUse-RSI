# OpenRSI

OpenRSI 是面向机器人自我改进（RSI）研究的可扩展框架，目标是让研究者方便地构建、运行和比较不同方法，研究机器人如何利用执行反馈与积累的经验改进后续任务表现。

研究者既可以替换记忆检索、上下文构建、检测与干预等算法组件，也可以自定义组件的调用顺序、监督时机与控制权交接流程。框架提供共用的模型与 benchmark 接口、执行管理和轨迹记录，让不同方法复用实验基础设施。

目前支持 LLM 直接生成动作或调用原语、LLM 委托 VLA/WAM，以及按需加入独立监督的执行方式。已接入“执行—评测—经验提炼—发布—再尝试”的可配置外循环；跨任务迁移、Skill 的真实复用效果与自动对照评测仍需完善，具体实现与验证范围见下方功能表。

默认从空 Memory 和空 Skill 库开始。框架提供记忆与技能的生成、管理、调用能力；历史经验、任务解法和实验记录不作为运行先验随核心包发布。外部参考方案须显式选择，见[经验与提示边界](docs/experience-boundary.md)。

## 文档导航

| 想了解什么 | 文档 |
| --- | --- |
| 安装仿真依赖、准备独立环境与兼容补丁 | [环境安装](environment/README.md) |
| 用 YAML 配置任务、模型、预算并启动实验 | [配置与启动](openrsi/config/launch/README.md) |
| LLM 能调用哪些原语，如何委托 VLA/WAM | [Agent 与原语指南](openrsi/components/agent/README.md#原语清单与开放范围) |
| 如何运行 Pi0.5 执行、LLM 检测与干预 | [RoboDojo 监督运行](openrsi/runtime/supervision/NATIVE.md) |
| 记忆如何保存、检索，以及 full / anchor / GAP 的区别 | [Memory 说明](openrsi/components/memory/README.md) |
| 运行时分栏查看模型、策略、环境与调度日志 | [实时实验界面](openrsi/ui/README.md) |
| 实验数据如何用于 VLM / 机器人训练，以及如何查看运行记录 | [训练数据](openrsi/runtime/DATASETS.md) · [运行记录](openrsi/runtime/RECORDING.md) · [实验命名](openrsi/runtime/NAMING.md) |
| 如何连接本地模型、远程 API、RPC 并分配角色 | [服务与接口](openrsi/runtime/services/README.md) |
| 可用的模型注册名及其 benchmark、动作格式 | [模型注册表](openrsi/config/policies.py) |
| 如何组合文件经验、VLA 抓取技能、探索和相对计划重放；RPent 兼容范围 | [记忆驱动的规划与探索](docs/memory-guided-exploration.md) |
| 指定 Pi0.5 / SAM3、原生 Codex 工具会话的安装、运行与实测 | [安装运行](docs/native-tool-setup.md) · [验证记录](docs/native-tool-validation-20261102.md) |
| LIBERO-PRO 官方模型、经验库及完整成功轨迹 | [沙拉酱入篮：安装与实测](docs/libero-pro-validation-20261102.md) |
| 流程方法如何运行、如何调整监督与经验提炼时机 | [Methods：流程设计与扩展](openrsi/methods/README.md) |
| 用 Python cells、感知和运动工具控制机器人 | [HexaShell 安装、运行与复现范围](docs/hexashell.md) |
| 独立验证与恢复、代码会话、Skills/Lessons 冻结与 Test | [EMERGE / EmbodiedEvo 接入与边界](docs/emerge-embodied-evo.md) |
| 用持久 Python cells、RGB 感知原语执行 RoboDojo | [PyRUA-Lean 安装、运行与复现范围](docs/pyrualean.md) |
| 多场景探索、知识冻结、独立测试与持久计划 | [研究流程与扩展](docs/research-workflows.md) |
| 从八篇论文确定功能范围、最小case与通过条件 | [论文功能验收基线](docs/rsi-paper-acceptance.md) |
| 选一个RSI方案后，如何运行、看懂流程并验收效果 | [按用户工作流验收](docs/rsi-workflow-acceptance.md) |
| 八个参考方案的独立功能、实现缺口、架构归属与最小验收 | [功能验收矩阵](docs/rsi-feature-validation-matrix.md) · [可筛选 CSV](docs/rsi-feature-validation-matrix.csv) |
| C01–C30 共用能力的逐项实测结果与缺陷 | [验收报告](docs/common-capabilities-validation-20261105.md) · [结果表](docs/common-capabilities-validation-20261105.csv) |
| 如何新增模型或 benchmark 接口 | [接入层指南](openrsi/integrations/README.md) |
| 各目录负责什么、模块之间如何调用 | [代码架构](openrsi/README.md) |
| 最近的架构调整、接口迁移与剩余工作 | [架构调整记录](docs/architecture-adjustment-20261105.md) |
| LLM 关节目标 / 末端路径规划、近期图像记忆与来源说明 | [运动规划接入](docs/roboprobe-integration.md) |
| 直控与监督案例的过程、LLM 输入输出和视频 | [案例与演示](docs/scissors-supervision-and-icl.md) |
| 2026-10-31 直控与监督的真实轨迹验证 | [验证报告](docs/refactor-validation-2026-10-31.md) |
| 项目目标、后续建设阶段与验收安排 | [设计与计划](docs/openrsi-design-and-roadmap.md) |

## 快速上手

### 1. 安装命令行入口

```bash
git clone --depth 1 -b xzx/user/openrsi_v0.3 https://github.com/MichaelGaoZT/OpenRSI.git
cd OpenRSI
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[runtime]'
python -m openrsi --help
```

Python 需要 3.10 或更高版本；RoboDojo 仿真使用独立的 Python 3.11 / Isaac Sim 5.1 环境，安装见[环境指南](environment/README.md)。上面的安装只包含框架依赖，模型权重、仿真器、任务资产及任务专用扩展包需要另行准备，均不打入核心安装包。RoboCasa、RoboTwin 使用各自的独立环境。

### 2. 选择运行配置

先预览一个 RoboDojo 的 LLM 直控方案，无需启动模型或仿真：

```bash
python -m openrsi launch --config openrsi/config/launch/icl_anchored.yaml --dry-run
```

该方案运行 `align_blocks`，使用本机已登录的 Codex、`xhigh` 推理等级、时间采样记忆（配置值 `anchored`），每轮最多执行 10 步。修改 YAML 中的任务、模型和预算即可调整实验。

准备好仿真依赖、任务资产和模型连接后，去掉 `--dry-run` 执行：

```bash
python -m openrsi launch --config openrsi/config/launch/icl_anchored.yaml
```

这里的 `launch --dry-run` 只检查配置格式并展示命令，不检查模型服务、权重或仿真资源是否可用。运行记录和视频保存在 `runs/`，任务是否成功以 benchmark 的评分为准。

### 3. 尝试其他运行方式

```bash
# 已安装对应环境后，检查场景启动、相机和基本动作，不调用模型
python -m openrsi benchmark robocasa --smoke-test --output runs/smoke/robocasa
python -m openrsi benchmark robotwin --smoke-test --output runs/smoke/robotwin

# 查看策略服务、记忆工具和结果分析入口
python -m openrsi serve --help
python -m openrsi memory --help
python -m openrsi analysis --help
```

运行“Pi0.5 执行 + LLM 监督”时，需要分别启动策略服务和 RoboDojo 环境。

实验运行期间，可在另一个终端执行 `python -m openrsi ui runs`，打开 `http://127.0.0.1:8765`，实时查看 LLM、Policy、Benchmark 和 Runtime 四类日志，展开输入输出及图片附件。

## 支持范围

### Benchmark 与模型

| Benchmark | 已有接入 | 验证情况 |
| --- | --- | --- |
| **RoboDojo** | LLM 直控；Pi0.5（FlashVLA / OpenPI）、OpenWAM 适配；窗口监督与原语干预 | 已实跑 LLM 直控和 Pi0.5 监督轨迹 |
| **RoboCasa v0.2** | 环境、控制与评分接口；LeRobot Pi0.5 适配；监督/恢复流程 | 已验证环境启动、RGB 观测和基本动作 |
| **RoboTwin** | 环境、控制与评分接口；RoboTwin Pi0.5 适配；监督/恢复流程 | 已验证环境启动、RGB 观测和基本动作 |
| **LIBERO（标准版）** | 统一生命周期、7D OSC 控制、双相机观测与机器人数据导出；支持两种新增 Agent 预设 | spatial task 0 已验证启动与真实控制；方法验收见[说明](docs/emerge-embodied-evo.md) |
| **LIBERO-PRO** | 官方 Pi0.5、LLM 工具规划、OSC 原语、深度定位与 SAM3；分层经验只读复用 | `libero_object_swap / task 2 / seed 0` 沙拉酱入篮，316 步原生判定成功 |

模型适配不代表任意权重都能使用：checkpoint 必须匹配任务、机器人和动作格式。

### 可以接入的接口

| 类型 | 接入方式 |
| --- | --- |
| 云端或自部署 LLM / VLM | Responses API、兼容 Chat Completions 的 HTTP 服务（如 Qwen 服务），以及本机 Codex 调用 |
| 本地 VLA / WAM | 注册模型加载器，配置权重路径、Python 环境和设备，由独立策略服务提供推理 |
| 模型文件中转 | `file_relay` + `serve file-relay`，共享目录请求/响应；回传真实 provider 证据，认证留在模型机器 |
| 远程策略与工具 | OpenRSI policy RPC、HTTP RPC，以及现有二进制推理协议 |
| 仿真环境 | 统一的 `reset / observe / execute / is_done / result / action_schema / close` 接口，通过适配器连接原生 benchmark |

模型连接方式与规划、监控、干预等角色分开配置；多个角色可以共用服务，也可以分别使用不同模型。密钥通过环境变量传入。

## 功能支持与 TODO

✅ 已实现　🟡 部分实现　⬜ 待实现。状态表示代码支持程度，实跑范围和剩余工作单独列出；“已实现”不代表在所有模型和 benchmark 上验证通过。

### 执行、检测与干预

这里的策略调用统一覆盖 VLA/WAM；目前真实监督轨迹使用 Pi0.5，OpenWAM 已有模型适配。

| 功能 | 状态 | 当前支持 / 后续工作 |
| --- | :---: | --- |
| **LLM 直接生成动作** | ✅ | 根据观测和 ICL 历史生成末端动作序列；RoboDojo `align_blocks` 已实跑成功 |
| **LLM 调用动作原语** | ✅ | 调用已注册的移动、旋转、夹爪等能力；通用 Agent 有组合测试，原语修复已实跑 |
| **LLM 调用 WAM** | ✅ | 通过 `policy.run` 指定策略、子任务和步数，执行后读取反馈再决策；委托、截断和缓存重置已测试；原生 Codex 会话委托指定 Pi0.5，RoboDojo 抓取已实跑成功（68 步） |
| **VLA/WAM 自主执行** | ✅ | 策略持续读取观测并生成动作；Pi0.5 已实跑，OpenWAM 等适配仍需补齐任务验证 |
| **LLM 监督 VLA/WAM** | ✅ | 按窗口筛查，必要时升级专家判定；RoboDojo + Pi0.5 已实跑 |
| **LLM 监督另一个 LLM 执行** | 🟡 | `episode` 可组合 LLM 动作策略与独立模型检测/干预；通用工具 Agent 的后台监督调度及真实 LLM + LLM 轨迹待验证 |
| **LLM 直接干预** | ✅ | 接管后调用原语修复、交回策略并复核；RoboDojo 已触发两次实际干预 |
| **LLM 调用 WAM 干预** | 🟡 | 已有策略委托能力；尚未接入 RoboDojo 窗口监督的修复分支，需补齐调度和实跑 |
| **本地规则检测** | ✅ | 停滞、空抓等遥测证据，以及动作跟踪与 IK 连续性检查 |
| **本地模型 / API 模型检测** | ✅ | 可接 Qwen 服务、远程 API 或 Codex；当前窗口监督实跑使用 Codex |
| **不同模型负责检测和干预** | ✅ | 可配置 Qwen 筛查、GPT 判定，或共用一个服务；接口已测试，Qwen + GPT 组合待实跑 |
| **任务进度与完成状态检测** | ⬜ | 检测协议可扩展；独立检测算法待实现，当前任务成功由 benchmark 评分 |

RoboDojo 原生监督窗口的修复能力目前限定为 `nudge / rotate / gripper`。

### Memory、ICL 与 Skill

| 功能 | 状态 | 当前支持 / 后续工作 |
| --- | :---: | --- |
| **单层 Memory + ICL：当前轨迹** | ✅ | 统一记录观测、动作、反馈和检测/干预事件，再转换为模型上下文 |
| **完整历史 ICL** | ✅ | `full` 导出全部历史；受模型上下文预算限制 |
| **时间采样记忆（anchor / GAP）** | ✅ | 按固定锚点选择历史，标记省略片段；底层记录仍完整保留，已用于直控实跑 |
| **示范 ICL** | ✅ | 支持示范构建、导入和 one-shot 配置；需要匹配任务及动作格式的示范包 |
| **双层 Memory + ICL：同类任务** | 🟡 | 已有任务/任务类经验导入、词项检索与上下文渲染；已接入证据驱动提炼和文件发布；同类任务迁移效果待评测 |
| **三层 Memory + ICL：跨任务** | 🟡 | 已有全局经验作用域与检索；跨层经验晋升、持续积累和迁移效果待完成 |
| **监控 Memory + Skill** | 🟡 | 检测事件可写入/读取记忆；可复用检查 Skill 库及其检索接入待实现 |
| **干预 Memory + Skill** | 🟡 | 已有失败记录、恢复经验检索和计划规则；统一恢复 Skill 库待实现 |
| **进程重启后恢复记忆** | ⬜ | 当前运行记忆在进程内；已有导出记录，尚无自动恢复机制 |

### 配置、接口与评测

| 功能 | 状态 | 当前支持 / 后续工作 |
| --- | :---: | --- |
| **VLM / LeRobot 训练数据保存** | ✅ | 日志按运行保留在 `runs/`，LLaMA-Factory 多模态样本与 LeRobot 视频/动作数据统一保存到独立训练集合，支持跨实验索引；逐控制步对齐状态/动作/图像，LeRobot 官方读回校验，缺失上下文或控制字段时明确标注/保留原记录。见[训练数据](openrsi/runtime/DATASETS.md) |
| **YAML/JSON 配置 + CLI 启动** | ✅ | 配置任务、模型、预算和记忆策略，支持命令预览 |
| **可替换流程方法** | ✅ | `agent`、`episode`、`window_supervision`、`exploration`、`campaign`、`shell_commands` 与 `native_policy` 工作流；可替换调用顺序和升级规则，复用 Runtime 的执行与记录；新流程需匹配执行上下文，支持 Python 注入和扩展包注册 |
| **独立验证与恢复（EMERGE 参考）** | 🟡 | 规划/验证分角色调用、通用操作说明和显式 workspace skill、连续恢复预算；可用通用持久计划栈及候选预测/评分接口；原版计划更新语义、并发专家及 Cosmos/Robometer 候选择优链仍待完善 |
| **代码经验冻结（EmbodiedEvo 参考）** | 🟡 | 持久 Python、真实动作反馈、Skills/Lessons 写入与哈希冻结、新 Test 只读；支持配置驱动的跨场景 Campaign；尚无原版同场景 reset 与冻结后 Test 场景采样，不包含许可不明的原执行器源码 |
| **机器人代码控制（HexaShell 参考）** | 🟡 | 持续 Python cells、14 个机器人接口、多视角测量、动作预检查与受阻/掉落反馈、图像窗口记忆；接入统一日志/UI；当前适配 RoboDojo，其他 benchmark 的此方法适配待完成 |
| **持久 Python cells（PyRUA-Lean 参考）** | 🟡 | 跨轮变量、RGB/SAM3 感知、IK 原语和工具反馈已迁入；真实 RoboDojo 初始观测与替身闭环通过，真实模型/SAM3 完整任务待验收 |
| **可配置检测时机** | ✅ | episode 执行前/后检测可选；窗口监督支持筛查开关、频率和修复后验证 |
| **经验驱动的探索外循环** | 🟡 | `exploration` 已连接尝试、真实评分、经验提炼与发布；Campaign 已连接配置驱动的跨场景尝试、两种知识协议冻结和新会话测试；方法专用场景协议与迁移效果对照待完善 |
| **相对 Skill 配方生成与重放** | 🟡 | 由分割、深度和工具轨迹生成相对计划；SAM3 + Pi0.5 冻结抓取计划重放已成功，更多运动/恢复分支待实测 |
| **模型连接与功能角色解耦** | ✅ | 本地模型、HTTP API、RPC 分别适配；规划、检测和干预可绑定或共享模型服务 |
| **统一服务配置覆盖所有执行模式** | 🟡 | 通用 Agent 已接入；ICL 与既有监督入口尚不能接收任意 services/bindings 组合 |
| **统一交互记录** | ✅ | 一次调用一个格式化 JSON，输入输出内联、二进制附件去重；界面与分析共用读取器，兼容旧 JSONL |
| **运行时实验界面** | ✅ | 分栏查看 LLM、Policy、Benchmark、Runtime，支持对话配对、工具反馈、图像和视频 |
| **轨迹记录、回放与视频分析** | ✅ | 保存模型输入输出、动作回执、记忆和视频；离线回放不等同于重新仿真 |
| **跨 benchmark 的完整任务评测** | 🟡 | RoboDojo 已验证直控与监督；RoboCasa/RoboTwin 已验证环境启动，策略任务、多种子及记忆/监督对照评测待补齐 |

模型与经验流程验证（2026-11-02）：RoboDojo 上已跑通原生 LLM 工具会话、SAM3 定位、指定 Pi0.5 抓取、经验发布与新会话回读、无 LLM 冻结计划重放。三次同 seed/layout 的流程运行均在 68 步成功；这不代表多任务成功率。配置、视频与验证边界见 [报告](docs/native-tool-validation-20261102.md)。LIBERO-PRO 还完成了一条官方 Pi0.5 + 分层经验的混合控制成功轨迹，详见 [实测报告](docs/libero-pro-validation-20261102.md)。

记录与界面验证（2026-11-03）：RoboDojo 的 LLM 委托 Pi0.5 抓取轨迹在 69 步获得原生评分 1.0；另用已停止的 ICL 轨迹检查直控记录。统一存储通过两份记录共 1340 条事件的无损还原和实时读取检查，不代表重新运行仿真。

第三方模型和 benchmark 的来源及许可证保留在 `licenses/`；ICL 与监督流程由 OpenRSI 自己组织实现。
