# 文档入口

使用与扩展以当前指南为准。带日期的验证报告保留当时的配置和结果，不表示新版本已重跑同一实验。

| 需求 | 入口 |
| --- | --- |
| 安装环境与准备模型 | [环境指南](../environment/README.md) |
| 理解目录和依赖 | [代码架构](../openrsi/README.md) |
| 理解五类职责与 Code/Model 实现 | [功能组合](functional-composition.md) · [Agent 管理上下文](agent-controlled-functions.md) |
| 创建或修改方法 | [Methods](../openrsi/methods/README.md) · [配置变体](../openrsi/methods/examples/README.md) |
| 了解支持范围 | [能力与限制](capabilities.md) · [v0.5 检查记录](v0.5-audit.md) |
| 查看日志、图像、代码和动作 | [UI](../openrsi/ui/README.md) · [记录格式](../openrsi/runtime/RECORDING.md) |
| 使用三类训练数据 | [训练数据](../openrsi/runtime/DATASETS.md) |
| 组织探索、冻结和独立测试 | [研究流程](research-workflows.md) |
| 验收方法核心机制 | [论文验收条件](rsi-paper-acceptance.md) · [功能检查表](rsi-feature-validation-matrix.md) |
| 开发与提交检查 | [开发规范](../CONTRIBUTING.md) |

`archive/` 保存已被当前设计替代的架构审查。`validation/` 和带日期的实验报告是历史证据；报告中标为“本地历史产物”的路径不随仓库发布。迁移 JSON 仍用于定位旧模块并检查目标文件；临时扫描清单、合并过程说明和格式检查快照由 Git 历史保存，不作为当前指南。
