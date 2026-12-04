# Read and analyze experiment records

`evaluation/records` reads pre-saved experiment records, providing progress, statistics, charts, and video. It does not start simulation, invoke models, or control the robot; task success and scores are based on results from the run records.

| File | Responsibilities |
| --- | --- |
| `live.py` | Experiments for real-time interface, incremental file reading, and attachment path validation |
| `training.py` / `training_records.py` / `dataset_paths.py` | Locate the independent training set, read the compact internal dialogue logs, LeRobot frames, and interface views; see standard training entry in runtime/DATASETS.md |
| `../metrics/token_usage.py` | Call volume deduplication, and SDK session cumulative statistics |
| `conversations.py` | Shared dialogue pairing: input, output, tool feedback, call usage, and session cumulative |
| `interaction_records.py` | Unified reading of new interaction files and historical JSONL |
| `live_interactions.py` | Build incremental live snapshots from interaction files in memory |
| `experiments.py` | Offline reading of updated events, results, and attachments, and timeline export |
| `records.py` | Read run metadata and JSONL, compatible with historical ICL log directory; real-time viewing allows ignoring incomplete last line |
| `status.py` | Print run progress and recent observations, without changing the experiment |
| `../metrics/summarize.py` | Generate `summary.json` by aggregating ICL trajectory, call consumption, IK rejection, and video data. |
| `../visualization.py` | Generate multi-camera video, keyframes, and measured end-effector trajectories for each ICL trajectory in the summary. |
| `../comparison/paired.py` | Summarize the control/treatment records from existing paired-supervised experiments. |
| `supervision.py` | Show online screening results, keyframes, and video for supervised experiments; do not use default values for unknown thresholds |

```bash
python -m pip install matplotlib  # Required by analysis supervision
python -m robouse_rsi analysis status /path/to/batch
python -m robouse_rsi analysis summarize /path/to/batch
python -m robouse_rsi analysis visualize /path/to/batch
python -m robouse_rsi analysis supervision /path/to/supervised-run
```

`status` and `summarize` accept a run directory containing `run.json`, or a directory at its parent level. The current reader supports ICL logs and native supervised logs, not a uniform log protocol for all benchmarks; visualization still requires saving the head, left and right arm views, as well as the state of the ICL dual-arm end effectors. When model or task metadata is missing, it is left unknown; historical experiments are not replaced with fixed names. Frame indices in keyframes represent the saved video frame indices, not the actual execution steps or wall-clock time.

`python -m robouse_rsi analysis paired` produces the success rate for each group on their respective scored episodes. The `paired` flag indicates the number of episodes with scores for both groups and the total number of records. Paired success rate is calculated only using these complete episodes, and `gains` and `losses` count the number of episodes where a failure transitions to success and vice versa, respectively.

The input organization for online supervision is located in `context/assembly/telemetry.py`, the telemetry rules are in `evaluation/detection/telemetry.py`, and general image stitching is in `utils/image/montage.py`. The module `runtime/recording/evidence.py` combines these functionalities and is used by `cli/commands/tools.py`, maintaining the original product name.

Post-hoc model audit is orchestrated by `evaluation/runners/audit.py`, with inputs constructed via `context/assembly/posthoc.py`, and invoked by the `orchestration.agents.StructuredAgent`, `runtime.services`, and `integrations.providers` components. The model is only called when explicitly specified with the `--audit` flag.

```bash
python -m robouse_rsi analysis supervision /path/to/run --audit
python -m robouse_rsi analysis supervision /path/to/run --audit --reviewer-config /path/to/services.json
```

Custom configurations must support the `generate` role's `judge` component; if not specified, use the default Codex service. Post-hoc judgment outputs are saved independently in `posthoc-judge/output.json` and do not overwrite online evaluations or benchmark scores.

## Unified experiment records

For runs containing `manifest.json`, `experiments.py` reads events by category and episode, validates attachments, and exports a timeline index. The `status`, `summarize`, and `visualize` commands accept both legacy ICL and current run directories. For current runs, visualization writes `visualization/timeline.json` with links to recorded videos. Where frames are missing, use the event timeline. [Record format](../../runtime/RECORDING.md)

The four-column runtime interface is started with `python -m robouse_rsi ui runs`, see [Real-time Experiment Interface](../../ui/README.md). The HTTP service and page belong to `ui/`; this directory only provides read access and does not depend on the UI or execution layer.
