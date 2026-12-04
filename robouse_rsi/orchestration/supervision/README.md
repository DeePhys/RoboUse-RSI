# Run supervised episodes on RoboCasa and RoboTwin

This page describes the RoboCasa / RoboTwin experiment entry point for `python -m robouse_rsi supervise`. **RoboDojo uses a separate native Python path**, with configuration and model input/output details see [RoboDojo Supervised Execution](NATIVE.md). Parameters, enumeration of conditions, and budget are defined for both entry points.

Spotter's six experiments currently have explicit `--preset` options; see the original parameters, RoboDojo-compatible configuration, and demonstration requirements in [Six Experiments Configuration](EXPERIMENTS.md).


This workflow is driven by a frozen VLA/WAM strategy, which advances the task. The monitoring model screens the executed windows and determines which ones require attention; upon confirmation that intervention is needed, the runtime strategy is paused, a budgeted action plan is executed, and the strategy is resumed with checks to verify if the repair is effective.

Implement the reference Spotter official library `zqc3117/Spotter` against the version `e90090cbbd625d27f140b771cf72dfe0110b4a9d`. Run the experiment only by calling RoboUse-RSI's own code and third-party models/benchmarks, without importing or executing the Spotter repository. Existing functionalities are reused according to their responsibilities, without setting up a separate paper-specific environment.

## Choose a supervision workflow

This page's RoboCasa/RoboTwin paired experiment is orchestrated by an existing shell driver and does not use `orchestration/workflows/window_supervision.py`, so its configurations such as `screen_every` cannot be directly passed in. RoboDojo's native Python window supervision uses `WindowSupervisionWorkflow`, which organizes screening and verification through `pending`, risk gating, and `verification_due`, with execution capabilities provided by Runtime.

The general `EpisodeWorkflow` includes a check procedure for action execution before and after, while `AgentWorkflow` organizes the tool decision loop. These workflows are currently not interchangeable as supervision entry points. The four workflows and their corresponding interfaces are described in [Methods Guide](../../methods/README.md).

## Usage

Run from the project root directory, first checking local resources:

```bash
.venv/bin/python -m robouse_rsi supervise pi05 OpenSingleDoor:0:0 --preflight
.venv/bin/python -m robouse_rsi supervise robotwin handover_block:0:0 --dry-run
```

Model service ready, run a task:

```bash
# POLICY_URL points to the running policy service; QWEN_PORTS selects the local model services.
export POLICY_URL=http://127.0.0.1:8900
export QWEN_PORTS=8301
.venv/bin/python -m robouse_rsi supervise pi05 OpenSingleDoor:0:0 \
  --engine qwen --execution bounded --max-ahead 1 --window-chunks 1 \
  --arm treat --max-interventions 8 --action-budget 8 --experiment-name door-supervised
```

`pi05` and `cosmos` correspond to RoboCasa; `robotwin` corresponds to RoboTwin. RoboDojo supervision uses `serve robodojo --rollout supervised`; the `supervise` host does not accept RoboDojo family and cannot be used directly.

Services are started using `python -m robouse_rsi policy <family>`, `python -m robouse_rsi judge`, or a pre-existing service compatible with the framework. Model paths, Python environment, and API credentials are still configured in the original service layer or on the local `environment/env.sh`. New entry points do not install models, do not download weights, and do not request models during pre-check. The `--preflight` flag only verifies local resources; actual validation of the service in online or real simulation environments must be performed by running the service.

## Supervision records

The experiment configuration snapshot of RoboDojo includes `supervision_backend: window_supervision`. RoboCasa and RoboTwin write `supervision_backend: paired_supervision` into each `results.jsonl` result. The `ctrl_only` flag indicates that only control group episodes are run.

## Execution stages and modules

| Steps | RoboUse-RSI Implementation |
| --- | --- |
| Create episodes, control/treatment, and queues with lanes | `runtime/launch/supervision_lane.sh`, `runtime/launch/supervision.py` |
| Model loading and policy reasoning | `integrations/models/`, `integrations/models/servers/`, `integrations/transport/inference/` |
| Environment Lifecycle, Actions, and Observations | `runtime/hosts/` combined with `integrations/benchmarks/` |
| Historical camera frames, action telemetry, and montage | `context/assembly/telemetry.py`, `utils/image/montage.py`, `cli/commands/tools.py` |
| Risk scoring, telemetry rules, and model anomaly handling | `evaluation/detection/screener.py` and `evaluation/runners/screening.py` are responsible for file I/O and GPU lease management. |
| VLM Decision, Planning, and Contextual Continuation | The driver sends the [review prompts](prompts/) through the configured [provider](../../integrations/providers/). |
| Action Capabilities and Parameter Validation | `execution.tools.ModelAPI`; native execution in `integrations/benchmarks/control/` |
| Experience retrieval, demonstration, and repair records | `context/selection/`; user data in `data/memory/` |
| Example build, pending review draft | `context/memory/ingestion/`, `context/memory/storage/` |

The model receives camera images, joint, end-effector and gripper state, executed actions, and feedback. The harness uses the success signal and object ground truth for episode termination and statistics. These values are excluded from the model prompt.

### Screening, intervention, and verification

Screening defaults to Qwen. Set `SCREENER_ENGINE=codex SCREENER_MODEL=gpt-6-astra SCREENER_EFFORT=medium` to use the locally logged Astra model instead. The model selection is controlled by the `--engine` flag. This change applies the original screening prompts, risk analysis, telemetry rules, and thresholds, and constitutes a model replacement experiment. Codex does not provide Qwen's `max_tokens` or `temperature` controls; actual models, parameters, and call evidence are saved in `screen_w<N>.json` and `screen_w<N>_codex/`. The `--no-screen` flag skips screening and does not invoke the above models.

For the supervised lane driver, activate the simulation environment or set `ROBOCASA_BIN` to its `bin` directory before launching.

Can set connection error parameters, such as `SCREENER_TIMEOUT=180` seconds, `QUOTA_TRIES=1`, and `QUOTA_WAIT=30` seconds, to control screening timeout and quota retry attempts; `CODEX_FALLBACK_AFTER=0` disables the independent API fallback. These parameters control error handling, not trajectory steps or intervention budget.

- The normal window first performs a screening. By default, only after two consecutive alarms will the decision be entered; new empty grasp rules that match can be re-reviewed immediately. Network errors and parsing errors are immediately requested for re-review and cannot be considered as normal results.
- The decision is returned as `ok`, `intervene`, or `giveup`. Only `intervene` and with budget allowance will the action window be opened. Invalid decisions are saved as the original response and cause the lane to fail, and cannot be assumed to be `ok`.
- `execute_plan` executes the plan in segments, preserving checkpoints, empty grasp, servo deviation, contact force, and budget termination conditions; returns execution logs and the updated image to enable the model to decide whether to continue or hand over the strategy.
- The repaired validation window bypasses the standard screening gate; it is allowed only for observation and reporting, and not for immediate re-implementation. A new intervention must be performed through the normal assessment process next time.
- Default simulation rewind is not allowed. `--action-budget` limits the number of actions per intervention, and `--plan-rounds` limits the number of plan rounds. `--window-chunks` specifies the number of chunks per window, not the number of underlying action steps per chunk.

### Asynchronous execution

`--execution bounded` lets the policy continue during asynchronous review. The montage combines all pending windows. `--max-ahead` defaults to 1 and can reach 2, for a maximum of three windows in the montage. If intervention is confirmed, the runner waits for the current action window to end and repairs from the current state. When the task ends, pending checks for that episode are canceled.

Asynchronous support for `qwen` and `api` decision channels without shell tools. The CLI agent uses `--execution sync`; no more silent switching of execution modes. `--no-screen` disables the first-level screening, `--arm ctrl` runs only the baseline strategy, and `--arm both` executes two groups on the same task/seed/episode.

## Memory and outputs

The default experience library is located at `data/memory/{robocasa,robotwin_noreset}/`, initially empty and not included in the source code release history. The default `--learn` flag is disabled; when enabled, it only writes to the `inbox` draft, and existing experiences are not automatically overwritten. Image demonstrations are uniformly stored at `data/fewshot_bank/<family>/<task>/<example>/`, which can be specified externally via the `FEWSHOT_BANK` environment variable; the `--one-shot` option requires pre-existing and valid demonstrations. External image demonstrations must be prepared separately and are not included in the source code distribution.

`runs/<experiment-name>/<time-seed>/` stores results.jsonl, window frames and telemetry, screening results, judge inputs and outputs, action plans, and execution logs. Evaluation ground truth is stored separately in `_truth/`. Asynchronous runs also record timing for window progression, waits, and takeovers.

Multi-condition statistics are executed with `python -m robouse_rsi analysis supervision-compare --manifest comparison.json`, with a list of runs `{"runs": ["run-a", "run-b"]}`. Each round of interaction, images, and actions are uniformly viewed via `python -m robouse_rsi ui runs`, see [Experimental Conditions](EXPERIMENTS.md).

## Compare episodes with and without supervision

Run the policy baseline and supervised group on the same task, seed, and episode using `--arm both`. Read the original results from the `results.jsonl` files of both groups, then examine the window-by-window records to identify which screening, takeover, and repair calls were triggered and how long each took.

For comparisons across runs, record the model source, environment, window size, and action budget. Report episodes with an incomplete arm separately. [Presets and metrics](EXPERIMENTS.md)
