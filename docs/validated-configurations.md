# 按基准选择实验配置

运行已有方法时，先选任务集，再选择与机器人动作空间匹配的策略和权重。下列配置对应具体的评测或演示回合。首次运行可从 RoboDojo 的方块对齐任务开始。[快速开始](quickstart.md)

## RoboDojo

| 方法 | 模型与执行方式 | 任务与结果 |
| --- | --- | --- |
| HarnessVLA | GPT-6 Astra 通过 Codex 规划，推理强度为 high，VPP2 策略使用 `joint2b_s100000` 权重 | Generalization Random 的 12 项任务，共 246 个计分回合。[动作预算与逐回合数据](evaluation/robodojo.md) |
| RoboICL | GPT-6 Astra 直接生成动作 | 折衣服示例执行 60 步，任务失败。[回合记录](../website/static/ui/recordings/fold_clothes/episode.json) |
| HexaShell | GPT-6 Astra 生成控制代码 | 拾剪刀示例执行 44 步，任务成功。[回合记录](../website/static/ui/recordings/scissors_pickup/episode.json) |

## RoboCasa365

要比较方法在厨房组合任务上的表现，请使用 **Composite-Seen** 的 16 项逐任务成绩。要观察策略调用过程，可以回放准备咖啡的 HarnessVLA 回合。规划器在 seed 12 调用 OpenWAM，机器人用 925 步完成任务。这条回放没有记录规划器版本和 checkpoint 修订号。[逐任务成绩](evaluation/robocasa365.md) · [准备咖啡回合](../website/static/ui/recordings/prepare_coffee/episode.json)

## LIBERO-PRO

复现 HarnessVLA 的 `libero_10_swap` 评测时，选择 π₀.₅ 权重 `pi05_libero130_fullshot`，将规划器设为 GPT-6 Astra、Responses API、low 推理强度。运行随库示例时，请在配置中选择所需后端。该组合已有计分回合，批量成功率尚未公布。[配置与启动](libero-pro.md)

## 按环境选择安装路径

从仓库根目录运行所需的安装命令。解释器路径和依赖要求见[环境安装](../environment/README.md)。

| 环境 | 安装命令 | 版本与运行条件 |
| --- | --- | --- |
| RoboDojo | `bash environment/install.sh --env robodojo` | 使用固定版本的源码和 Isaac Sim 5.1。按任务下载场景资产。 |
| RoboTwin 2.0 | `bash environment/install.sh --env robotwin` | 使用 CUDA 12.1 的 nvcc 编译 cuRobo。 |
| RoboCasa v0.2 | `bash environment/install.sh --env robocasa` | 安装组合为 RoboCasa 0.2.0、robosuite 1.5.1 和 MuJoCo 3.2.6。运行 RoboCasa365 Composite-Seen 需另行准备 365 版代码、资产、任务清单和场景划分。 |
| LIBERO-PRO | `bash environment/install.sh --env libero-pro` | MuJoCo 3.3.0，`libero_10_swap` 包含 10 项任务。 |
| OpenWAM | `bash environment/install.sh --policy openwam` | 安装策略服务后，根据基准的观测与动作接口选择 checkpoint。 |
