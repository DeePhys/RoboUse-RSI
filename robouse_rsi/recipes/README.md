# Experiment recipes

Select the directory to read YAML files from. Commands, experiment parameters, and supervision conditions are parsed by their respective loaders.

| Table of Contents | Purpose | Use the entry |
| --- | --- | --- |
| [launch/](launch/README.md) | Save the complete CLI command, interpreter, and parameters | `python -m robouse_rsi launch --config FILE` |
| [experiments/](experiments/) | Agent, policy, or exploration settings used for the specified task | corresponding to the `--config` or RoboDojo's `--agent-config` |
| [supervision/](supervision/) | Configure the Spotter's supervision model, history window, and intervention conditions in RoboDojo | `python -m robouse_rsi serve robodojo --rollout supervised --reviewer-config FILE` |
| [training/](training/) | Specify the data, model, and training parameters for offline fine-tuning | `llamafactory-cli train FILE` |

The [RoboDojo EMERGE launch recipe](launch/emerge_policy_robodojo.yaml) selects the task and references [component and service settings](experiments/emerge_policy_robodojo.yaml) through `agent_config`. Edit the corresponding method under [methods/](../methods/README.md) to change its workflow, components, or prompts.

When comparing Spotter supervision settings, select one of the six RoboDojo configurations from the `supervision/` directory. The old command's path `experiments/spotter_robodojo_*.yaml` will still resolve to the same configuration. [Supervision Conditions Comparison](../orchestration/supervision/EXPERIMENTS.md) · [Fine-tuning Procedure](../../docs/finetuning.md)
