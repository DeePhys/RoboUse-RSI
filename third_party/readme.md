# Third-party components

当前通过 Git submodule 登记：

- [RoboDojo](https://github.com/robodojo-benchmark/RoboDojo)
- [RoboTwin](https://github.com/RoboTwin-Platform/RoboTwin)
- [OpenWAM](https://github.com/OpenWAM-Official/OpenWAM)
- [RPent](https://github.com/RLinf/RPent)

普通 clone 不会下载其内容。使用 `git submodule update --init <path>` 按需初始化。

历史实验项目不作为框架级依赖保存；需要的通用实现按职责归入 RoboUse-RSI 对应模块。

官方 benchmark 应放在本目录并使用各自独立环境：

- `RoboDojo/`：`ROBODOJO_PYTHON`
- `RoboTwin/`：`ROBOTWIN_PYTHON`

仿真环境主体由外部项目提供；RoboUse-RSI 中少量观测与控制适配片段的来源另列于许可清单。

按需初始化 RoboTwin：

```bash
git submodule update --init --depth 1 --filter=blob:none third_party/RoboTwin
```

HexaShell 和 PyRUA-Lean 的公开方法已按职责迁入 RoboUse-RSI，不需要初始化这两个项目的子模块。来源、许可证及修改说明见 [许可清单](../THIRD_PARTY_NOTICES.md)和[来源映射](../docs/provenance/integration-sources.json)；用法见 [shell 工具流程](../robouse_rsi/methods/hexa_shell/README.md) 和 [Python cells 流程](../robouse_rsi/methods/pyrua_lean/README.md)。SAM3 仍作为外部模型依赖，RoboDojo 仍作为外部 benchmark 调用。
