# 实验运行配置

按照读取 YAML 的入口选择目录。命令、实验参数和监督条件由各自的加载器解析。

| 目录 | 用途 | 使用入口 |
| --- | --- | --- |
| [launch/](launch/README.md) | 保存完整的 CLI 命令、解释器和参数 | `robouse-rsi launch --config FILE` |
| [experiments/](experiments/) | 指定任务使用的 Agent、策略或探索设置 | 对应命令的 `--config` 或 RoboDojo 的 `--agent-config` |
| [supervision/](supervision/) | 配置 RoboDojo 中 Spotter 的监督模型、历史窗口和干预条件 | `robouse-rsi serve robodojo --rollout supervised --reviewer-config FILE` |
| [training/](training/) | 指定离线微调使用的数据、模型和训练参数 | `llamafactory-cli train FILE` |

例如，[EMERGE 的启动配置](launch/emerge_policy_robodojo.yaml) 选择 RoboDojo 任务，再通过 `agent_config` 引用[该实验的组件与服务参数](experiments/emerge_policy_robodojo.yaml)。修改参考方法本身的工作流、组件或提示词，请编辑 [methods/](../methods/README.md) 下对应的方法。

原位于 `experiments/spotter_robodojo_*.yaml` 的六份监督配置已迁至 `supervision/`，文件名和参数相同。已有启动命令传入旧的内置路径时，监督入口会读取新位置。[监督条件对照](../orchestration/supervision/EXPERIMENTS.md) · [微调流程](../../docs/finetuning.md)
