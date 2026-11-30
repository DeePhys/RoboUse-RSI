# RoboUse-RSI 文档

从[项目首页](../README.md)安装 CLI 并预览第一个方法。以下入口按研究和开发中要完成的任务排列。

| 我要做什么 | 从哪里开始 |
| --- | --- |
| 准备模型、权重和仿真环境 | [环境与依赖](../environment/README.md) · [模型接入](../robouse_rsi/integrations/models/README.md) · [基准接入](../robouse_rsi/integrations/benchmarks/README.md) |
| 选择参考方法、改提示词或替换组件 | [参考方法与扩展](../robouse_rsi/methods/README.md) · [代码架构](../robouse_rsi/README.md) |
| 配置服务地址、绑定模型或保存启动命令 | [服务配置](../robouse_rsi/runtime/services/README.md) · [启动配置](../robouse_rsi/recipes/launch/README.md) · [CLI](../robouse_rsi/cli/README.md) |
| 回放实验，核对模型输入、执行反馈和评分 | [轨迹查看器](../robouse_rsi/ui/README.md) · [运行目录命名](../robouse_rsi/runtime/NAMING.md) · [记录格式](../robouse_rsi/runtime/RECORDING.md) |
| 查看项目主页、公开评测结果与演示轨迹 | [网站与展示数据](../website/README.md) |
| 整理训练样本或微调模型 | [训练数据导出](../robouse_rsi/runtime/DATASETS.md) · [多模态微调](finetuning.md) |

## 专项实验

- **复现固定基线**。准备参考版本、依赖和资产，核对所用评测协议。[复现指南](reference-baselines.md)
- **探索与独立测试**。分配探索预算，冻结知识，在新会话中测试。[跨回合实验](research-workflows.md)
- **连接特定环境**。配置 RoboDojo 的原生工具，或准备 LIBERO-PRO 的任务与初始状态。[RoboDojo 原生工具](native-tool-setup.md) · [LIBERO-PRO](libero-pro.md)
- **比较推理部署**。复用模型服务，记录吞吐和延迟。[推理服务复用](inference-acceleration.md)

开发新能力前可查阅[贡献规范](../CONTRIBUTING.md)。外部代码和资产的版本、许可与归属见[来源索引](provenance/README.md)。
