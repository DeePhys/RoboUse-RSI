# Where to configure each feature

| What needs to be changed | Position | Who reads |
| --- | --- | --- |
| A workflow, component, prompt, or service binding method | [methods/](../methods/README.md) Directory of methods corresponding to the specified method. | `methods run` runs methods by method name |
| model, task, or budget of a certain experiment | [recipes/experiments/](../recipes/experiments/) | corresponding Agent, exploration, or strategy entry |
| RoboDojo Online Supervision Screening, Confirmation, and Intervention Conditions | [recipes/supervision/](../recipes/supervision/) | `serve robodojo --rollout supervised --reviewer-config` |
| A repeatable CLI command | [recipes/launch/](../recipes/launch/README.md) | `launch --config` expands to the command and its parameters |
| Offline training hyperparameters | [recipes/training/](../recipes/training/) | [Fine-tuning Procedure](../../docs/finetuning.md) |
| Resource download URL, fixed version, or checksum information | [assets/manifests/](../../assets/manifests/) | Downloader and Asset Checker |
| Default values and configuration rules shared by multiple methods | This directory | Configuration loader and validation code |

`config/defaults/` stores default values for CLI, context, and memory, while `config/presets/` contains component fragments that can be referenced by default values. The task and protocol files for RoboDojo actions are located in `icl/`, with prompts and reference settings in `prompts/` and `references/`, respectively. Prompt templates specific to methods are released with each method, such as the [EMERGE-Policy skill documentation](../methods/emerge_policy/prompts/skills/) and [RoboProbe task instructions](../methods/robo_probe/prompts/tasks/).

[method/](method/) Method declaration parsing. The `load_method()` function combines inheritance and default values, while `prepare_method()` binds components to a specified Runner and generates executable configuration. The historical selector parses factories and parameters during configuration, and actual objects are created by the [Context](../context/selection/factory.py) at assembly time. The working directory and startup command for accelerated benchmarking experiments are prepared by the [evaluation module](../evaluation/comparison/acceleration_cases.py).

For example, modify RoboICL's default history selection rule by editing [RoboICL components.yaml](../methods/robo_icl/components.yaml). Adjust the action block length for a single experiment directly to preview the startup parameters:

```bash
python -m robouse_rsi launch --config robouse_rsi/recipes/launch/icl_anchored.yaml --set action_horizon=20 --dry-run
```

Model weights, demonstration trajectories, and experiment outputs are saved in an external asset directory. See [Environment Installation Guide](../../environment/README.md) for installing dependencies and third-party source code versions.

When migrating an existing script, use `python -m robouse_rsi` on the command line and `robouse_rsi` in Python imports. The entry points for custom plugins are `robouse_rsi.methods` and `robouse_rsi.trial_executors`.
