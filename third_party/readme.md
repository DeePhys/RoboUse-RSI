# 外部依赖

`third_party/` 放置模型、仿真与评测环境、数据处理和模型训练工具的第三方源码。八种参考方法的实现与配置位于 [robouse_rsi/methods](../robouse_rsi/methods/README.md)。需要与原作者实现对照时，请在仓库外准备[独立复现环境](../docs/reference-baselines.md)。

| 用途 | 依赖 |
| --- | --- |
| 仿真与评测 | RoboDojo、RoboTwin、RoboCasa、robosuite、LIBERO、LIBERO-PRO，以及对应的物理、规划和环境适配库 |
| 模型与推理 | OpenWAM、π0.5（FlashVLA、OpenPI 和 RLinf 推理接口）、SAM3 |
| 模型微调 | LLaMA-Factory |

RoboDojo、RoboTwin 和 OpenWAM 通过 Git 子模块管理，可以单独初始化。例如，运行 `git submodule update --init --depth 1 --filter=blob:none third_party/RoboTwin` 安装 RoboTwin 源码。其他依赖按需安装，版本见[环境配置](../environment/README.md)；模型权重和数据由[资产清单](../assets/manifests/)管理。

集成方法的原作者、版本、许可证与适配范围见[第三方许可说明](../THIRD_PARTY_NOTICES.md)。
