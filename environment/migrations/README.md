# 升级已有的 RoboDojo 环境

如果你的 RoboDojo 或 IsaacLab 源码使用过旧版补丁，在仓库根目录运行以下命令。全新安装请按[环境安装](../README.md)选择基准。

```bash
python3 environment/setup-benchmarks.py --prepare
```

[迁移脚本](restore-benchmark-sources.py) 先检查相关文件，按 SHA-256 识别两份旧服务文件并恢复到固定版本，再用反向补丁移除其余三项修改。若源码包含其他改动，脚本会停止，请先查看第三方目录的差异。已完成迁移的目录可以重复运行。

| 旧补丁 | 现有实现 |
| --- | --- |
| RoboDojo 历史服务适配 | `robouse_rsi/integrations/benchmarks/robodojo/factory.py` 注入客户端、设置资源和结果路径；`control/robodojo_execution.py` / `observations/robodojo_capture.py` 处理动作和观测；`robouse_rsi/evaluation/runners/robodojo.py` 绑定执行流程与失败记录 |
| `isaaclab-disable-hang-dialog.patch` | `robouse_rsi/runtime/hosts/kit_args.py` 提供默认启动参数并尊重用户显式设置 |
| `isaaclab-sim6.patch` / `robodojo-sim6.patch` | 使用匹配的 Python 3.11 / Sim 5.1 独立环境；Sim 6 暂不支持 |

升级后，动作、观测和启动参数由上表对应的 RoboUse-RSI 模块处理。
