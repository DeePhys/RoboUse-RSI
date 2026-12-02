# 已退役补丁迁移

迁移脚本通过 SHA-256 识别两份历史 RoboDojo 服务文件，用固定版本恢复原文。其余三项修改通过反向补丁移除。[迁移脚本](restore-benchmark-sources.py) 会先检查所有相关文件，确认没有冲突才执行迁移。迁移完成后重复运行不会再次修改文件。

| 旧补丁 | 现有实现 |
| --- | --- |
| RoboDojo 历史服务适配 | `robouse_rsi/integrations/benchmarks/robodojo/factory.py` 注入客户端、设置资源和结果路径；`control/robodojo_execution.py` / `observations/robodojo_capture.py` 处理动作和观测；`robouse_rsi/evaluation/runners/robodojo.py` 绑定执行流程与失败记录 |
| `isaaclab-disable-hang-dialog.patch` | `robouse_rsi/runtime/hosts/kit_args.py` 提供默认启动参数并尊重用户显式设置 |
| `isaaclab-sim6.patch` / `robodojo-sim6.patch` | 使用匹配的 Python 3.11 / Sim 5.1 独立环境；Sim 6 暂不支持 |

没有继续应用的 RoboDojo / IsaacLab 补丁。环境差异通过 RoboUse-RSI 的版本检查、启动配置和适配层处理，保持第三方源码干净。

从项目根目录运行 `python3 environment/setup-benchmarks.py --prepare` 准备源码并执行必要迁移。脚本遇到非已知修改时停止，请先检查第三方目录的差异；新安装和依赖版本见 [环境安装](../README.md)。
