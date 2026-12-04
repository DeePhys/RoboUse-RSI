# Experiment recipes

Recipes save experiment and deployment settings; [methods/](../methods/README.md) maintains reusable method implementations and defaults. Choose a recipe by its entry point: its configuration format and explicit references determine what it loads, not its directory. For shared settings, see the [configuration guide](../config/README.md).

| Directory | Purpose | Entry point |
| --- | --- | --- |
| [launch/](launch/README.md) | Save the complete CLI command, interpreter, and parameters | `python -m robouse_rsi launch --config FILE` |
| [pipelines/](pipelines/) | Configure the benchmark, agent, context, and memory for a pipeline run | `python -m robouse_rsi run --config FILE` |
| [experiments/](experiments/) | Method variants, agent, policy, or exploration settings | `methods run --config FILE` for method variants; the corresponding runner's `--config` or RoboDojo's `--agent-config` for native configurations |
| [supervision/](supervision/) | Configure the Spotter's supervision model, history window, and intervention conditions in RoboDojo | `python -m robouse_rsi serve robodojo --rollout supervised --reviewer-config FILE` |
| [roboprobe/](roboprobe/) | Select tasks and layouts for motion evaluation | `python -m robouse_rsi evaluate motion --manifest FILE` |
| [training/](training/) | Specify the data, model, and training parameters for offline fine-tuning | `llamafactory-cli train FILE` |

The [one-shot pipeline](pipelines/icl_one_shot.json) runs through the ICL CLI. [icl_monitored.json](pipelines/icl_monitored.json) illustrates the pipeline schema for active monitoring, which the ICL CLI does not support.

For a method variant, prefer the method schema with `extends` and only the changed settings, as in the [context selection example](experiments/context_model_selection.yaml). A complete runner configuration, such as the [LIBERO-PRO agent recipe](experiments/native_tool_libero.yaml), does not inherit [HarnessVLA's defaults](../methods/harness_vla/settings.yaml); similar service definitions are independent configuration values.

The [RoboDojo EMERGE launch recipe](launch/emerge_policy_robodojo.yaml) selects the task and references [component and service settings](experiments/emerge_policy_robodojo.yaml) through `agent_config`. Edit that referenced file for this experiment; it does not inherit `methods/emerge_policy/settings.yaml`. The [HexaShell shell configuration](experiments/hexashell.yaml) enables generic commands with `source_root: null`; it does not inherit the named method's cells configuration.

When comparing Spotter supervision settings, select one of the six RoboDojo configurations from the `supervision/` directory. The old command's path `experiments/spotter_robodojo_*.yaml` will still resolve to the same configuration. [Supervision Conditions Comparison](../orchestration/supervision/EXPERIMENTS.md) · [Fine-tuning Procedure](../../docs/records/finetuning.md)
