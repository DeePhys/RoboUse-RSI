# 已验证的运行配置

选择要复现的基准，先核对任务集、策略和模型后端。下表分别列出批量计分、单回合轨迹和安装检查所覆盖的范围。

## RoboDojo

| 方法 | 策略与规划器 | 验证记录 |
| --- | --- | --- |
| HarnessVLA | VPP2 `joint2b_s100000`，GPT-6 Astra，Codex，high | Generalization Random 的 12 项任务、246 个计分回合。[动作预算与原始记录](evaluation/robodojo.md) |
| RoboICL | GPT-6 Astra 直接生成动作 | 折衣服运行 60 步，原生判定失败。[回合记录](../website/static/ui/recordings/fold_clothes/episode.json) |
| HexaShell | GPT-6 Astra 生成控制代码 | 拾剪刀运行 44 步，原生判定成功。[回合记录](../website/static/ui/recordings/scissors_pickup/episode.json) |

首次运行 RoboICL 可使用 `align_blocks` 的 Codex 配置。[快速开始](quickstart.md)

## RoboCasa365

HarnessVLA 在 Composite-Seen 的 16 个任务上公布了逐任务成功率。另一个可检查的实例是准备咖啡的单回合记录，seed 12，925 步，原生判定成功。记录中可见 OpenWAM 技能调用，规划器版本和 checkpoint 修订号未注明。[逐任务成绩](evaluation/robocasa365.md) · [准备咖啡回合](../website/static/ui/recordings/prepare_coffee/episode.json)

## LIBERO-PRO

HarnessVLA 在 `libero_10_swap` 已有计分回合。该次评测使用 π₀.₅ 的 `pi05_libero130_fullshot` 和 GPT-6 Astra，规划器通过 Responses API 调用，推理强度为 low。公开榜单尚无该组合的批量成绩。随库示例有独立的后端配置，复现时应核对这一项。[配置与运行步骤](libero-pro.md) · [公开榜单](../website/static/benchmark-results.json)

## 按环境选择安装路径

| 目标 | 仓库入口 | 已核验的范围 |
| --- | --- | --- |
| RoboDojo | `bash environment/install.sh --env robodojo` | 固定版本源码和 Isaac Sim 5.1 运行时检查；运行具体任务还需对应场景资产。 |
| RoboTwin 2.0 | `bash environment/install.sh --env robotwin` | 仿真环境安装、cuRobo 编译通过。 |
| RoboCasa v0.2 | `bash environment/install.sh --env robocasa` | 验证版本为 RoboCasa 0.2.0、robosuite 1.5.1、MuJoCo 3.2.6。复现 **RoboCasa365 Composite-Seen** 还需匹配 365 版代码、资产、任务列表及场景 split；当前安装入口提供的是 v0.2。 |
| LIBERO-PRO | `bash environment/install.sh --env libero-pro` | 已在 MuJoCo 3.3.0 环境中加载 `libero_10_swap` 的 10 个任务。 |
| OpenWAM 策略服务 | `bash environment/install.sh --policy openwam` | 新环境已通过模型组件 CUDA 前向检查。端到端仿真还需选择适配该任务动作空间的 checkpoint。 |

检查特定方法时，先看[方法配置](../robouse_rsi/methods/README.md)，再核对任务、模型服务、资产和动作预算。运行目录中保留配置、任务与 seed、原生判定和轨迹后，即可将该次验证链接到对应组合。
