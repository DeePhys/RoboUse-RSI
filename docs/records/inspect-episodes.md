# Inspect a failed episode and export its records

Start with the run directory printed by the evaluation command. It contains `manifest.json`, the run-level `result.json`, and an `episodes/` directory. Set `run_dir` to that directory in the shell where you run RoboUse-RSI.

```bash
run_dir=/path/to/runs/experiment/run
python -m robouse_rsi ui "$run_dir"
```

Open `http://127.0.0.1:8765`. To compare runs, pass their parent directory to the same command. If the run is on another machine, start the viewer there and forward its port. [Remote access](../../robouse_rsi/ui/README.md#remote-access) · [Run directory naming](../../robouse_rsi/runtime/NAMING.md)

## Find the episode outcome

1. Select the benchmark, method, and task. Choose **Failed** to find unsuccessful trajectories. Use **All** to also inspect interrupted or unscored episodes.
2. Open the trajectory and note its episode ID. The benchmark verdict and the execution status for that attempt are in `episodes/<episode_id>/result.json`.
3. Read `task.success` alongside `execution.status` and `execution.reason`. For example, `completed` with `success: false` means the evaluation finished and the benchmark scored a failure. If the verdict is `null`, the episode has no recorded success score. For an execution error or interruption, start with the stop reason and any logs in `diagnostics/<episode_id>/`.

## Trace the decision and action

Move the replay to the last frame where the scene still looks as expected. In **Stage Events**, select **LLM** to inspect the planner's recorded input and response, or **Policy** to inspect the policy call. Compare the requested action with the next benchmark response and camera observation. This lets you distinguish a mistaken instruction from an action that was only partly executed.

If a call is too large to inspect in the viewer, open its JSON under `episodes/<episode_id>/llm/` or `policy/`. Across categories, use the event's `sequence` to establish order. The recording reference describes the fields, media, and attachments. [Experiment record format](../../robouse_rsi/runtime/RECORDING.md)

## Export conversations and trajectories

With standard recording and `recording.primary: both`, RoboUse-RSI automatically attempts export when the run finishes. A failed task can still yield a complete model conversation or an executed action chunk. Open the run's `manifest.json` to see what was saved.

| What you find | What to do |
| --- | --- |
| `dataset_store.root` and `dataset_store.source` | Open `<root>/sources/<source>/`. Look under `llm/<episode_id>/` for ShareGPT conversations and `robot/<episode_id>/` for LeRobot trajectories. Instruction-conditioned actions, when available, are under `robot_instruction/<episode_id>/`. |
| `recording.training_export.status` is `skipped` | Read its `reason`. For a run with some exported episodes, check `recording.training_export.skipped_episodes` for the episode you selected. |
| `recording.finalization_error` | Read the error, correct the reported dependency or recording issue, then retry finalization on the finished run. |

To finalize eligible recordings manually, use the run directory from the first step. Run this command in a second terminal if the viewer is still open, setting `run_dir` there as well.

```bash
python -m robouse_rsi datasets finalize "$run_dir"
```

The command prints the dataset location and export status. For LeRobot dependencies, export destinations, and sample selection, see the [dataset export reference](../../robouse_rsi/runtime/DATASETS.md#configure-and-resume-export). To train on exported conversations, continue to [multimodal fine-tuning](finetuning.md).
