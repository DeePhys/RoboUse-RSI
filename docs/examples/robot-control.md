# 两种机器人控制流程的演示

本页使用 2026 年 10 月 31 日整理的历史录像，展示策略监督和 LLM 直接动作两种交互方式。它们的任务、方法与运行版本不同，不能用于比较方法优劣，也不代表当前版本的系统评测。

## 策略执行与监督修复

RoboDojo `general_pickup` 要求抬起薄荷绿色剪刀。Pi0.5 输出普通动作，GPT 筛查、判定并提出局部修复。

[观看三视角视频](../media/scissors-and-icl/scissors-three-cameras.mp4)

![判断、修复与复核的关键帧](../media/scissors-and-icl/scissors-intervention.jpg)

画面从左到右为左腕、头部、右腕，视频按记录帧每秒 2 帧慢放。这条轨迹执行了两次修复：第一次张爪后上抬被 IK 拒绝；第二次根据反馈缩小上抬幅度，完成局部运动，再将控制交回 Pi0.5。

| 记录 | 结果 |
| --- | --- |
| 场景 | seed 0、layout 0 |
| 控制步 | 200：191 策略步、9 修复步 |
| 模型调用 | 16 次筛查、3 次普通判定、2 次复核 |
| 原生结果 | score 0，success=false |

局部修复执行成功没有带来任务成功。这段录像适合说明“检测—接管—修复—交回—复核”的过程；没有无干预对照，不能据此判断监督提高了成功率。当前运行命令见 [RoboDojo 监督指南](../../openrsi/orchestration/supervision/NATIVE.md)。

## LLM 直接输出动作

RoboDojo `align_blocks` 要求使用三角尺对齐积木并复位。此历史运行使用 RoboICL 的 **0-shot** 条件，GPT 根据观测和交互历史直接输出动作，没有专家示范或 Pi0.5 委托。

[观看三视角视频](../media/scissors-and-icl/icl-three-cameras.mp4)

![对齐积木的关键帧](../media/scissors-and-icl/icl-keyframes.jpg)

视频相对保存版本慢放 4 倍，视角顺序同上。模型先调整三角尺姿态，再推动积木、松开并复位。

| 记录 | 结果 |
| --- | --- |
| 场景 | seed 0、layout 0 |
| 动作窗口 | 每轮最多 10 步 |
| 模型调用与执行 | 14 次决策、135 个实际控制步 |
| 原生结果 | score 100，success=true |

最后一轮在任务终止后停止，因此不是 140 步。这是单条成功轨迹，不是 1-shot 增益实验。当前配置与示范设置见 [RoboICL](../../openrsi/methods/robo_icl/README.md)，历史选择机制见 [记忆选择示例](memory-selection.md)。

## 在自己的实验中展示

保留任务与预算说明、模型实际输入、动作回执、原生评分和录像。行为过程用视频展示，关键输入和失败原因用 UI 展示；采用相同任务与种子的对照后再比较结果。具体操作见 [实验检查指南](../experiment-inspection.md)。
