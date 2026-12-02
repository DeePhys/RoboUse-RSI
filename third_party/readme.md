# 外部依赖

`third_party/` 放置模型、仿真与评测环境、数据处理和模型训练工具的第三方源码。八种参考方法的实现与配置位于 [robouse_rsi/methods](../robouse_rsi/methods/README.md)。

| 用途 | 依赖 |
| --- | --- |
| 仿真与评测 | RoboDojo、RoboTwin、RoboCasa、robosuite、LIBERO、LIBERO-PRO，以及对应的物理、规划和环境适配库 |
| 模型与推理 | OpenWAM、π0.5（FlashVLA、OpenPI 和 RLinf 推理接口）、SAM3 |
| 模型微调 | LLaMA-Factory |

根据要运行的基准和策略准备源码。例如，`bash environment/install.sh --env robotwin --sources-only` 会获取固定版本的 RoboTwin 和 cuRobo。已有同版本 checkout 会直接复用。完整安装命令见[环境配置](../environment/README.md)；模型权重和数据由[资产清单](../assets/manifests/)管理。

集成方法的原作者、版本、许可证与适配范围见[第三方许可说明](../THIRD_PARTY_NOTICES.md)。
