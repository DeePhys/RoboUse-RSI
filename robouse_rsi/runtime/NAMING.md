# Experiment naming

This guide explains how to specify experiment names, and how the UI and training dataset are located from the same source. Names only organize outputs and do not alter tasks, seeds, or methods. The paths are relative to the external asset root directory; results and training datasets can also be set via `ROBOUSE_RSI_RESULTS_ROOT` and `ROBOUSE_RSI_DATASET_ROOT`. The default directory structure is "experiment group / one run / single trajectory".

```text
runs/
└── robodojo-align_blocks-icl-anchor25/
    └── 20261104-143052-s0/
        ├── manifest.json
        ├── config.yaml
        ├── result.json
        ├── episodes/episode_000/
        └── artifacts/

data/datasets/default/sources/<experiment>--<run>/
├── source.json
├── llm/episode_000/
├── robot/episode_000/
├── robot_instruction/episode_000/
└── images/
```

| Content | Rules |
| --- | --- |
| Experiment Name | `benchmark-task-method-key-variable`, for example `robodojo-align_blocks-icl-anchor25` |
| run directory | Local time `YYYYMMDD-HHMMSS-s<seed>`; omit seed if seed is unknown or multiple seeds are present |
| Simultaneous startup | Automatically append a short suffix to filenames to avoid overwriting when creating directories in parallel execution. |
| trajectory | All episodes are uniformly labeled with `episode_000`, `episode_001`, and so on; the cell or attempt identifier for exploration methods is stored in metadata, while the experience product retains its own cell name. |
| Detailed Parameters | Model, inference level, execution window, layout, and budget are saved in `config.yaml`. |
| Run results | Saved in `result.json`, without renaming due to success, failure, or interruption |

ICL defaults to distinguishing between `full` and `anchor<interval>`, where the interval is taken as the actual `live_anchor_interval`, not the memory capacity. When an agent has a policy capability, it defaults to `tool-policy`; otherwise, it defaults to `direct`. This is a naming default value, and users should explicitly set clear method labels for custom workflows. The supervised entry uses `supervised-policy`.

## Set an experiment name

ICL, Agent, exploration, RoboDojo simulation entry, and policy evaluation support `--experiment-name`. The name uses lowercase letters, digits, `-`, and `_`, up to 120 characters, and cannot contain directory paths.

```bash
python -m robouse_rsi icl align_blocks --shots 0 \
  --memory-strategy anchored --action-horizon 10 \
  --experiment-name robodojo-align_blocks-icl-exec10

python -m robouse_rsi agent \
  --config robouse_rsi/recipes/experiments/native_tool_libero.yaml \
  --experiment-name libero-pro-pick-tool-policy
```

Agent / Exploration YAML also supports:

```yaml
experiment:
  name: robodojo-align_blocks-tool-policy
  # Optional naming metadata; does not change the simulator, algorithm, or random seed.
  benchmark: robodojo
  task: align_blocks
  method: tool-policy
  variant: baseline
  seed: 0
```

CLI name takes precedence over YAML. When no explicit name is provided, the program derives it from the benchmark, task, and method in the configuration; for attached environments without task information, explicit metadata can be set. The `--results-root` argument specifies the parent directory for the automatically generated results folder. The explicit `--output` flag for Agent / exploration / policy evaluation still refers to the exact output path.

## View and launch runs

The `name` field in `manifest.json` is the experiment name, `experiment` stores the name field, and `run_label` is the name of the current run directory; `run_id` remains the internal unique identifier. The interface uses the experiment name and displays the time, seed, and run status. Log attachments and events are associated with the run root directory. Training file paths are relative to the independent source shards, and image paths within samples are relative to the root directory of the training set.

Interface requires manifest to contain `experiment` and `run_label`; any legacy manifest lacking these fields must be explicitly reorganized. Batch ICL scheduling files are stored under `runs/batches/` with naming convention for batches, and sub-experiments use the same rules. Batch supervised training uses `--experiment-name` to specify the experiment group, with a new run created each time. The `--output-dir` specified in the professional evaluation and service startup command is executed according to the path provided by the caller.
