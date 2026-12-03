# Experiment recipes

Choose a recipe by its entry point. For method defaults and shared settings, see the [configuration guide](../config/README.md).

| Directory | Purpose | Entry point |
| --- | --- | --- |
| [launch/](launch/README.md) | Save the complete CLI command, interpreter, and parameters | `python -m robouse_rsi launch --config FILE` |
| [pipelines/](pipelines/) | Configure the benchmark, agent, context, and memory for a pipeline run | `python -m robouse_rsi run --config FILE` |
| [experiments/](experiments/) | Agent, policy, or exploration settings used for the specified task | corresponding to the `--config` or RoboDojo's `--agent-config` |
| [supervision/](supervision/) | Configure the Spotter's supervision model, history window, and intervention conditions in RoboDojo | `python -m robouse_rsi serve robodojo --rollout supervised --reviewer-config FILE` |
| [roboprobe/](roboprobe/) | Select tasks and layouts for motion evaluation | `python -m robouse_rsi evaluate motion --manifest FILE` |
| [training/](training/) | Specify the data, model, and training parameters for offline fine-tuning | `llamafactory-cli train FILE` |

The [one-shot pipeline](pipelines/icl_one_shot.json) runs through the ICL CLI. [icl_monitored.json](pipelines/icl_monitored.json) illustrates the pipeline schema for active monitoring, which the ICL CLI does not support.

The [RoboDojo EMERGE launch recipe](launch/emerge_policy_robodojo.yaml) selects the task and references [component and service settings](experiments/emerge_policy_robodojo.yaml) through `agent_config`. Edit the corresponding method under [methods/](../methods/README.md) to change its workflow, components, or prompts.

When comparing Spotter supervision settings, select one of the six RoboDojo configurations from the `supervision/` directory. The old command's path `experiments/spotter_robodojo_*.yaml` will still resolve to the same configuration. [Supervision Conditions Comparison](../orchestration/supervision/EXPERIMENTS.md) · [Fine-tuning Procedure](../../docs/records/finetuning.md)
