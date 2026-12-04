# Configuration guide

Choose a configuration file by the command you intend to run.

| What you want to change | Where to edit | Entry point |
| --- | --- | --- |
| The workflow, components, prompts, or service bindings for a named method | [methods/](../methods/README.md) | `python -m robouse_rsi methods run NAME` |
| A saved command, including its arguments and overrides | [recipes/launch/](../recipes/launch/README.md) | `python -m robouse_rsi launch --config FILE` |
| The benchmark, policy, context, and memory for a pipeline run | [recipes/pipelines/](../recipes/pipelines/) | `python -m robouse_rsi run --config FILE` |
| An agent, policy, or exploration experiment | [recipes/experiments/](../recipes/experiments/) | The corresponding runner's `--config` or `--agent-config` |
| Screening, confirmation, and intervention for a supervised RoboDojo run | [recipes/supervision/](../recipes/supervision/) | `python -m robouse_rsi serve robodojo --rollout supervised --reviewer-config FILE` |
| Offline training | [recipes/training/](../recipes/training/) | See the [fine-tuning guide](../../docs/records/finetuning.md) |

For example, [RoboICL's components file](../methods/robo_icl/components.yaml) selects the history strategy when running the named method. The [one-shot pipeline](../recipes/pipelines/icl_one_shot.json) separately specifies one demonstration and the API backend for a configured run. Preview a different action horizon for the [anchored launch recipe](../recipes/launch/icl_anchored.yaml) with the following command.

```bash
python -m robouse_rsi launch --config robouse_rsi/recipes/launch/icl_anchored.yaml --set action_horizon=20 --dry-run
```

## Find shared settings by responsibility

| What do you want to change? | Location |
| --- | --- |
| Who plans or delegates, and when a run pauses or recovers | [orchestration/](orchestration/), including [intervention rules](orchestration/intervention.json) |
| What the agent sees or remembers | [context/](context/), including [presentation](context/context.json) and [memory defaults](context/memory.json) |
| How to execute a policy or constrain a robot action | [execution/policies/](execution/policies/) and [execution/control/](execution/control/) |
| What counts as a risk, or which trials to evaluate | [evaluation/](evaluation/), including [detection thresholds](evaluation/detection.json) and the RoboProbe batch manifest loader |
| How to train a component | Method-specific learning hooks live with their [methods](../methods/README.md). Offline training recipes live in [recipes/training/](../recipes/training/). |

Agent configuration validation lives in [orchestration/agent.py](orchestration/agent.py). For supervision settings and Spotter presets, see [orchestration/supervision.py](orchestration/supervision.py).

For a supervised run, tune [detection.json](evaluation/detection.json) to change when the reviewer flags risk, [intervention.json](orchestration/intervention.json) to change how the planner responds, and [repair limits](execution/control/supervision.py) to change how far a recovery can move the robot.

## Method, runtime, and integration settings

| Location | Contents |
| --- | --- |
| [method/](method/) | Read method declarations with `load_method()` and prepare a runner with `prepare_method()`. |
| [runtime/](runtime/) | [Launch recipes](runtime/launch.py), [service bindings](runtime/services.py), recording, and [CLI defaults](runtime/cli.json). |
| [integrations/](integrations/) | [Benchmark registry](integrations/benchmarks.py), [policy registry](integrations/policies.py), simulator dependencies, and PI0.5 model settings. |
| [robotics/](robotics/) | Robot geometry, joint settings, and observation conventions. |
| [presets/](presets/) | Reusable configuration fragments. |

For RoboICL, edit the [image encoding and camera layout](context/image_profiles.py), [policy dialogue settings](execution/policies/action_dialogue.py), or [batch defaults](runtime/icl_batch.py). The [method guide](../methods/robo_icl/README.md) links the experiment presets and per-task overrides.

Use [pipeline.py](pipeline.py) to load a complete pipeline. The [RoboProbe smoke recipe](../recipes/roboprobe/smoke.json) selects a single task and layout. The [RPent provenance record](../../docs/provenance/rpent.json) lists the upstream revision, model assets, and adapter changes. See the [asset manifests](../../assets/manifests/) and [environment guide](../../environment/README.md) for dependencies and model weights.

Custom plugins register through the `robouse_rsi.methods` and `robouse_rsi.trial_executors` entry point groups.
