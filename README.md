# OpenRSI

OpenRSI 用于搭建和评测机器人任务流程：接入模型和仿真环境，让 LLM 规划动作、调用原语或委托 VLA/WAM 执行，再按需加入记忆、检测与干预。

执行与监督可以分别选择模型。例如，用 Pi0.5 执行动作，用 LLM 检查进展，发现问题后接管修复，再交回策略继续执行。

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

Python 需要 3.10 或更高版本；RoboDojo 的共享仿真环境使用 Python 3.12。上面的安装只包含框架依赖，模型权重、仿真器和任务资产需要另行准备，见[环境安装说明](environment/README.md)。RoboCasa、RoboTwin 使用各自的独立环境。

### 2. 选择运行配置

先预览一个 RoboDojo 的 LLM 直控方案，无需启动模型或仿真：

```bash
python -m openrsi launch --config openrsi/config/launch/icl_anchored.yaml --dry-run
```

该方案运行 `align_blocks`，使用本机已登录的 Codex、`xhigh` 推理等级、anchor 记忆，每轮最多执行 10 步。修改 YAML 中的任务、模型和预算即可调整实验，参数说明见[配置指南](openrsi/config/launch/README.md)。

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

运行“Pi0.5 执行 + LLM 监督”，按[监督运行指南](openrsi/runtime/supervision/NATIVE.md)分别启动策略服务和 RoboDojo 环境。完整案例和视频见[直控与监督演示](docs/scissors-supervision-and-icl.md)。

## 支持范围

### Benchmark 与模型

| Benchmark | 已有接入 | 验证情况 |
| --- | --- | --- |
| **RoboDojo** | LLM 直控；Pi0.5（FlashVLA / OpenPI）、OpenWAM 适配；窗口监督与原语干预 | 已实跑 LLM 直控和 Pi0.5 监督轨迹 |
| **RoboCasa v0.2** | 环境、控制与评分接口；LeRobot Pi0.5 适配；监督/恢复流程 | 已验证环境启动、RGB 观测和基本动作 |
| **RoboTwin** | 环境、控制与评分接口；RoboTwin Pi0.5 适配；监督/恢复流程 | 已验证环境启动、RGB 观测和基本动作 |

模型适配不代表任意权重都能使用：checkpoint 必须匹配任务、机器人和动作格式。模型注册名见[策略目录](openrsi/config/policies.py)。

### 可以接入的接口

| 类型 | 接入方式 |
| --- | --- |
| 云端或自部署 LLM / VLM | Responses API、兼容 Chat Completions 的 HTTP 服务（如 Qwen 服务），以及本机 Codex 调用 |
| 本地 VLA / WAM | 注册模型加载器，配置权重路径、Python 环境和设备，由独立策略服务提供推理 |
| 远程策略与工具 | OpenRSI policy RPC、HTTP RPC，以及现有二进制推理协议 |
| 仿真环境 | 统一的 `reset / observe / execute / is_done / result / close` 接口，通过适配器连接原生 benchmark |

模型连接方式与规划、监控、干预等角色分开配置；多个角色可以共用服务，也可以分别使用不同模型。密钥通过环境变量传入。具体配置见[服务层说明](openrsi/services/README.md)。

## 完成情况与 TODO

### 已完成

- [x] 统一模型、benchmark、服务和工具接口；支持 YAML/JSON 配置与 CLI 启动。
- [x] LLM 直接生成动作；通用 Agent 可调用感知、动作原语和有步数上限的策略委托。
- [x] 统一记忆单元及输入/输出转换协议；支持完整历史（full）和锚点采样（anchor/GAP）。
- [x] 任务、任务类和全局经验的作用域与词项检索接口；示范构建与导入工具。
- [x] 本地规则/API 模型检测、有限预算干预、修复后复核与控制权交回。
- [x] 保存模型输入输出、动作回执、记忆和视频，提供回放与分析工具。
- [x] RoboDojo 真实闭环验证：LLM 直控成功完成 `align_blocks`；Pi0.5 监督轨迹触发两次干预。

最近一次代码验证（2026-10-31）：**298 项测试、6 项子测试通过**。监督轨迹最终未完成抓取任务；流程跑通与任务成功分别记录，见[验证报告](docs/refactor-validation-2026-10-31.md)。

### 待完成

- [ ] **补齐真实任务验证**：通用 Agent 的原语与 WAM 委托组合，以及 LLM 执行 + 独立 LLM 监督；目前相关接口和测试已有，实跑覆盖仍有限。
- [ ] **完善多层记忆**：在现有作用域和检索接口上，实现轨迹经验提炼、任务类/跨任务复用、经验晋升与重启恢复。
- [ ] **建立 Skill 库**：把检查与恢复过程整理成可复用、可验证的技能，并接入记忆检索。
- [ ] **统一运行入口**：让 ICL 和既有监督流程都能通过同一套服务/角色配置组合运行。
- [ ] **扩展检测与干预**：补充进度、完成状态等检测算法，验证直接修复与委托策略修复两条路径。
- [ ] **完成系统评测**：补齐 RoboCasa/RoboTwin 策略任务实跑、多任务多种子评测，以及记忆和监督的对照实验。

架构分工见[代码架构说明](openrsi/README.md)，后续安排见[设计与计划](docs/openrsi-design-and-roadmap.md)。第三方模型和 benchmark 的来源及许可证保留在 `licenses/`；ICL 与监督流程由 OpenRSI 自己组织实现。
