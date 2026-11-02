# OpenRSI

OpenRSI 用于搭建和评测机器人任务流程：接入模型和仿真环境，让 LLM 规划动作、调用原语或委托 VLA/WAM 执行，再按需加入记忆、检测与干预。

执行与监督可以分别选择模型。例如，用 Pi0.5 执行动作，用 LLM 检查进展，发现问题后接管修复，再交回策略继续执行。

## 文档导航

| 想了解什么 | 文档 |
| --- | --- |
| 安装仿真依赖、准备独立环境与兼容补丁 | [环境安装](environment/README.md) |
| 用 YAML 配置任务、模型、预算并启动实验 | [配置与启动](openrsi/config/launch/README.md) |
| LLM 能调用哪些原语，如何委托 VLA/WAM | [Agent 与原语指南](openrsi/agent/README.md#原语清单与开放范围) |
| 如何运行 Pi0.5 执行、LLM 检测与干预 | [RoboDojo 监督运行](openrsi/runtime/supervision/NATIVE.md) |
| 记忆如何保存、检索，以及 full / anchor / GAP 的区别 | [Memory 说明](openrsi/memory/README.md) |
| 如何连接本地模型、远程 API、RPC 并分配角色 | [服务与接口](openrsi/services/README.md) |
| 可用的模型注册名及其 benchmark、动作格式 | [模型注册表](openrsi/config/policies.py) |
| 各目录负责什么、模块之间如何调用 | [代码架构](openrsi/README.md) |
| 直控与监督案例的过程、LLM 输入输出和视频 | [案例与演示](docs/scissors-supervision-and-icl.md) |
| 最近一次重构后的测试结果与真实轨迹表现 | [验证报告](docs/refactor-validation-2026-10-31.md) |
| 项目目标、后续建设阶段与验收安排 | [设计与计划](docs/openrsi-design-and-roadmap.md) |

## 快速上手

### 1. 安装命令行入口

```bash
git clone -b user/xzx/openrsi_v0.1 https://github.com/MichaelGaoZT/OpenRSI.git
cd OpenRSI
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[runtime]'
python -m openrsi --help
```

Python 需要 3.10 或更高版本；RoboDojo 的共享仿真环境使用 Python 3.12。上面的安装只包含框架依赖，模型权重、仿真器和任务资产需要另行准备。RoboCasa、RoboTwin 使用各自的独立环境。

### 2. 选择运行配置

先预览一个 RoboDojo 的 LLM 直控方案，无需启动模型或仿真：

```bash
python -m openrsi launch --config openrsi/config/launch/icl_anchored.yaml --dry-run
```

该方案运行 `align_blocks`，使用本机已登录的 Codex、`xhigh` 推理等级、anchor 记忆，每轮最多执行 10 步。修改 YAML 中的任务、模型和预算即可调整实验。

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

## 支持范围

### Benchmark 与模型

| Benchmark | 已有接入 | 验证情况 |
| --- | --- | --- |
| **RoboDojo** | LLM 直控；Pi0.5（FlashVLA / OpenPI）、OpenWAM 适配；窗口监督与原语干预 | 已实跑 LLM 直控和 Pi0.5 监督轨迹 |
| **RoboCasa v0.2** | 环境、控制与评分接口；LeRobot Pi0.5 适配；监督/恢复流程 | 已验证环境启动、RGB 观测和基本动作 |
| **RoboTwin** | 环境、控制与评分接口；RoboTwin Pi0.5 适配；监督/恢复流程 | 已验证环境启动、RGB 观测和基本动作 |

模型适配不代表任意权重都能使用：checkpoint 必须匹配任务、机器人和动作格式。

### 可以接入的接口

| 类型 | 接入方式 |
| --- | --- |
| 云端或自部署 LLM / VLM | Responses API、兼容 Chat Completions 的 HTTP 服务（如 Qwen 服务），以及本机 Codex 调用 |
| 本地 VLA / WAM | 注册模型加载器，配置权重路径、Python 环境和设备，由独立策略服务提供推理 |
| 远程策略与工具 | OpenRSI policy RPC、HTTP RPC，以及现有二进制推理协议 |
| 仿真环境 | 统一的 `reset / observe / execute / is_done / result / close` 接口，通过适配器连接原生 benchmark |

模型连接方式与规划、监控、干预等角色分开配置；多个角色可以共用服务，也可以分别使用不同模型。密钥通过环境变量传入。

## 功能支持与 TODO

✅ 已实现　🟡 部分实现　⬜ 待实现。状态表示代码支持程度，实跑范围和剩余工作单独列出；“已实现”不代表在所有模型和 benchmark 上验证通过。

### 执行、检测与干预

这里的策略调用统一覆盖 VLA/WAM；目前真实监督轨迹使用 Pi0.5，OpenWAM 已有模型适配。

| 功能 | 状态 | 当前支持 / 后续工作 |
| --- | :---: | --- |
| **LLM 直接生成动作** | ✅ | 根据观测和 ICL 历史生成末端动作序列；RoboDojo `align_blocks` 已实跑成功 |
| **LLM 调用动作原语** | ✅ | 调用已注册的移动、旋转、夹爪等能力；通用 Agent 有组合测试，原语修复已实跑 |
| **LLM 调用 WAM** | ✅ | 通过 `policy.run` 指定策略、子任务和步数，执行后读取反馈再决策；委托、截断和缓存重置已测试，真实模型委托待实跑 |
| **VLA/WAM 自主执行** | ✅ | 策略持续读取观测并生成动作；Pi0.5 已实跑，OpenWAM 等适配仍需补齐任务验证 |
| **LLM 监督 VLA/WAM** | ✅ | 按窗口筛查，必要时升级专家判定；RoboDojo + Pi0.5 已实跑 |
| **LLM 监督另一个 LLM 执行** | 🟡 | 已有独立决策角色和检测接口；通用 Agent 的监督调度与完整闭环待接通、实跑 |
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
| **Anchor / GAP 记忆检索** | ✅ | 按固定锚点选择历史，标记省略片段；底层记录仍完整保留，已用于直控实跑 |
| **示范 ICL** | ✅ | 支持示范构建、导入和 one-shot 配置；需要匹配任务及动作格式的示范包 |
| **双层 Memory + ICL：同类任务** | 🟡 | 已有任务/任务类经验导入、词项检索与上下文渲染；经验自动提炼和同类任务复用验证待完成 |
| **三层 Memory + ICL：跨任务** | 🟡 | 已有全局经验作用域与检索；跨层经验晋升、持续积累和迁移效果待完成 |
| **监控 Memory + Skill** | 🟡 | 检测事件可写入/读取记忆；可复用检查 Skill 库及其检索接入待实现 |
| **干预 Memory + Skill** | 🟡 | 已有失败记录、恢复经验检索和计划规则；统一恢复 Skill 库待实现 |
| **进程重启后恢复记忆** | ⬜ | 当前运行记忆在进程内；已有导出记录，尚无自动恢复机制 |

### 配置、接口与评测

| 功能 | 状态 | 当前支持 / 后续工作 |
| --- | :---: | --- |
| **YAML/JSON 配置 + CLI 启动** | ✅ | 配置任务、模型、预算和记忆策略，支持命令预览 |
| **模型连接与功能角色解耦** | ✅ | 本地模型、HTTP API、RPC 分别适配；规划、检测和干预可绑定或共享模型服务 |
| **统一服务配置覆盖所有执行模式** | 🟡 | 通用 Agent 已接入；ICL 与既有监督入口尚不能接收任意 services/bindings 组合 |
| **轨迹记录、回放与视频分析** | ✅ | 保存模型输入输出、动作回执、记忆和视频；离线回放不等同于重新仿真 |
| **跨 benchmark 的完整任务评测** | 🟡 | RoboDojo 已验证直控与监督；RoboCasa/RoboTwin 已验证环境启动，策略任务、多种子及记忆/监督对照评测待补齐 |

最近一次代码验证（2026-10-31）：**298 项测试、6 项子测试通过**。Pi0.5 监督轨迹虽完成两次干预，最终仍未完成抓取任务；流程执行与任务成功分别记录。

第三方模型和 benchmark 的来源及许可证保留在 `licenses/`；ICL 与监督流程由 OpenRSI 自己组织实现。
