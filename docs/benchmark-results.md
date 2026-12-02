# 公开评测结果

| 基准与任务集 | HarnessVLA 任务平均成功率 | 公开数据 |
| --- | ---: | --- |
| [RoboDojo · Generalization Random](evaluation/robodojo.md) | 39.1% | 12 项任务，246 个计分回合，含逐回合 CSV 和复算命令 |
| [RoboCasa365 · Composite-Seen](evaluation/robocasa365.md) | 31.8% | 16 项任务的公布比例及方法汇总 |

任务平均成功率给每项任务相同的权重。若任务的计分回合数不同，合并所有回合会得到另一个值。例如 RoboDojo 合并后是 116 / 246（47.2%）。

复现实验可查阅各基准的权重、后端和环境版本。下载榜单 JSON 可以比较其他方法的成绩。[实验配置](validated-configurations.md) · [完整榜单数据](../website/static/benchmark-results.json)

## 发布新成绩

随数据注明任务集与 split、代码及 checkpoint 版本、规划器与后端、seed 或布局、动作和决策预算。逐任务保留计划数、成功数、实际计分数和中断尝试数，并给出结果文件与汇总命令。发布费用时注明模型单价、日期、币种和缓存输入计费方式。
