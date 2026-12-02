# RoboUse-RSI 文档

RoboUse-RSI 用同一套运行器连接具身方法、模型和仿真环境，保存每个回合的观测、调用和任务结果。第一次使用，可以从[回放一条轨迹](quickstart.md)开始。

## 入门

- [快速开始](quickstart.md) · 回放随库的拾剪刀实验，或运行自己的第一个 RoboDojo 回合。
- [安装与环境](../environment/README.md) · 按基准安装仿真器，准备策略权重和场景资产。

## 实验示例

- [RoboDojo 原生工具](native-tool-setup.md) · 为规划器配置工具并启动仿真。
- [LIBERO-PRO 策略评测](libero-pro.md) · 设置扰动任务、初始状态和 π₀.₅ 策略。
- [冻结经验的配对实验](paired-knowledge.md) · 在相同布局上比较有无探索经验的两次执行。

## 评测结果

[成绩总览](benchmark-results.md)汇总已公开的任务集、成功率和计分口径。

- [RoboDojo · Generalization Random](evaluation/robodojo.md) · 查看逐任务成功数，下载回合记录并复算成功率。
- [RoboCasa365 · Composite-Seen](evaluation/robocasa365.md) · 查看 16 个厨房任务的逐项结果与方法汇总。
- [已验证的运行配置](validated-configurations.md) · 按基准查找策略、规划器、后端及验证记录。

## 使用指南

- **运行实验** · [启动配置](../robouse_rsi/recipes/launch/README.md) / [跨回合探索与测试](research-workflows.md) / [并发评测](inference-acceleration.md)
- **检查回合** · [轨迹查看器](../robouse_rsi/ui/README.md) / [运行目录](../robouse_rsi/runtime/NAMING.md) / [记录格式](../robouse_rsi/runtime/RECORDING.md)
- **使用训练数据** · [导出数据](../robouse_rsi/runtime/DATASETS.md) / [多模态微调](finetuning.md)

## 开发参考

- [代码架构](../robouse_rsi/README.md) · [方法与组件](../robouse_rsi/methods/README.md) · [模型适配](../robouse_rsi/integrations/models/README.md) · [基准适配](../robouse_rsi/integrations/benchmarks/README.md)
- [服务配置](../robouse_rsi/runtime/services/README.md) · [命令行](../robouse_rsi/cli/README.md) · [贡献指南](../CONTRIBUTING.md) · [第三方来源](provenance/README.md)
