# Save a launch command in YAML

`python -m robouse_rsi launch` reads a recipe and previews or executes its saved CLI command, parameters, interpreter, and working directory. To modify a named method's algorithm, responsibility binding, or prompt, use [method configuration](../../methods/README.md).

The [RoboICL Quick Start recipe](roboicl_quickstart.yaml) directly calls `icl` with `shots: 0` and `max_steps: 10`, saving the episode to `runs/quickstart`. These values are independent of the named RoboICL method's [one-shot default](../../methods/robo_icl/components.yaml); changing that default does not change this recipe. Follow the [quick start](../../../docs/quickstart.md#run-your-first-episode) to prepare the environment, launch the task, and inspect your run.

Preview existing startup files in the repository root directory, and check the commands after expansion. Removing the `--dry-run` flag will start the actual process.

```bash
python -m robouse_rsi launch --config robouse_rsi/recipes/launch/icl_anchored.yaml --dry-run
python -m robouse_rsi launch --config robouse_rsi/recipes/launch/icl_anchored.yaml --set action_horizon=20 --dry-run
```

[icl_anchored.yaml](icl_anchored.yaml) selects `icl align_blocks`, with default values of zero demonstrations, historical capacity 25, and action window 10. The reference method `methods run robo_icl` has its own independent default values.

| Field | meaning |
| --- | --- |
| `version`, `command` | Current format version is `1`. Commands must be registered in RoboUse-RSI and support multi-level subcommands. |
| `arguments` | Pass positional arguments in order |
| `options` | Keys correspond to CLI options; scalar values are passed as single values, and lists are passed as multiple values. Boolean values `true` add a switch, `false` or `null` are omitted. |
| `python`, `cwd` | Optional interpreter and working directory. These fields are relative paths based on a YAML file, and the relative path passed to the target command is based on the working directory. |

`--set` takes precedence over options defined in the file, with unspecified options using the default value of the target command. Preview checks command routing and parameter expansion, and models, environments, and assets are still checked at runtime by the target entry point. [CLI](../../cli/README.md) · [Environment Preparation](../../../environment/README.md)
