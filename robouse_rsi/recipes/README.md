# 实验运行配置

按照读取 YAML 的入口选择目录。命令、实验参数和监督条件由各自的加载器解析。

| 目录 | 用途 | 使用入口 |
| --- | --- | --- |
| [launch/](launch/README.md) | 保存完整的 CLI 命令、解释器和参数 | `robouse-rsi launch --config FILE` |
| [experiments/](experiments/) | 指定任务使用的 Agent、策略或探索设置 | 对应命令的 `--config` 或 RoboDojo 的 `--agent-config` |
| [supervision/](supervision/) | 配置 RoboDojo 中 Spotter 的监督模型、历史窗口和干预条件 | `robouse-rsi serve robodojo --rollout supervised --reviewer-config FILE` |
| [training/](training/) | 指定离线微调使用的数据、模型和训练参数 | `llamafactory-cli train FILE` |

例如，[EMERGE 的启动配置](launch/emerge_policy_robodojo.yaml) 选择 RoboDojo 任务，再通过 `agent_config` 引用[该实验的组件与服务参数](experiments/emerge_policy_robodojo.yaml)。修改参考方法本身的工作流、组件或提示词，请编辑 [methods/](../methods/README.md) 下对应的方法。

比较 Spotter 的监督设置时，从 `supervision/` 选择六组 RoboDojo 配置之一。旧命令中的 `experiments/spotter_robodojo_*.yaml` 路径仍会解析到同名配置。[监督条件对照](../orchestration/supervision/EXPERIMENTS.md) · [微调流程](../../docs/finetuning.md)
