# Training data

Experiment results and training samples are stored separately. The default result root directory is the external assets directory's `runs/`, and the training dataset is located in the same asset root directory at `data/datasets/default/`. These can be specified using `ROBOUSE_RSI_RESULTS_ROOT` and `ROBOUSE_RSI_DATASET_ROOT`, or set in the experiment configuration via `recording.dataset_root`.

First, prepare an independent data environment, then start the experiment or restore and export. Based on the training objective, select model dialogue, task action, or a sequence of actions with policy instructions from the same episode.

| Training objective | Save format | Learning correspondence |
| --- | --- | --- |
| Distillation of models such as Qwen-VL | `llm/<episode>/` – LLaMA-Factory multimodal ShareGPT | Model received actual text, images, history, tools, and constraints → Original response for this episode |
| Standard Task Strategy | `robot/<episode>/segment_*`, LeRobot v3 | Current display and state + original task instructions → actual executed action |
| Strategies for interpreting upper-level model commands | `robot_instruction/<episode>/segment_*`, LeRobot v3 | Current display and state + actual subtask instructions given to the strategy by GPT or similar models → actual executed actions under this delegation |

The default `recording.primary: both` automatically attempts to export three categories of data after the run completes, without requiring manual configuration changes. When a model is invoked but no robot control is present, only valid model samples are generated; when no verifiable model instruction delegation is available, only `robot_instruction/<episode>/index.json` is written to indicate the reason for exclusion, and no empty `segment_*` files are created. The goal of model distillation is to capture observed response behaviors, not internal reasoning that cannot be observed, and it does not guarantee that the distilled model can fully replicate the full capabilities of the teacher model.

```text
runs/<experiment>/<run>/
├── manifest.json                  # dataset_store identifies the dataset and source shard
├── config.yaml / result.json
├── episodes/<episode>/
│   ├── llm/*.json                 # Inputs, outputs, and usage for each call
│   ├── benchmark/*.json           # Observations, executed actions, and results
│   ├── policy/*.json              # Policy interactions
│   └── runtime/*.json             # Scheduling, tool responses, and errors
└── artifacts/                     # Images and arrays referenced by the run

data/datasets/default/             # Self-contained dataset, movable independently of runs
├── catalog.json                   # Index of experiments, outcomes, samples, and robot segments
├── dataset_info.json              # LLaMA-Factory registry for all nonempty datasets
├── README.md                      # Example training configuration
└── sources/<experiment>--<run>/    # Source shard; name collisions receive a numeric suffix
    ├── source.json                # run_id, log location, outcome, code version, and checksums
    ├── llm/<episode>/
    │   ├── samples.json           # Multimodal ShareGPT samples
    │   └── index.json             # Row numbers, provenance, usage, outcomes, and exclusions
    ├── images/                    # Training images, deduplicated within this shard
    ├── robot/<episode>/segment_000/              # Original task instruction
    │   ├── data/chunk-000/file-000.parquet
    │   ├── videos/observation.images.<camera>/chunk-000/file-000.mp4
    │   └── meta/                  # Features, statistics, tasks, episode boundaries, and video offsets
    └── robot_instruction/<episode>/
        ├── index.json             # Alignment results, segments, and exclusions
        └── segment_000/           # Subtask instruction from the model
            ├── data/ / videos/ / meta/ # Standard LeRobot v3 layout
            └── instruction.json   # Instruction, teacher role/model, delegation record, and source steps
```

Multiple experiments use the same dataset collection, eliminating the need to individually navigate log directories to locate training files. The `catalog.json` consolidates all sources; `dataset_info.json` uniformly registers VLM shards, allowing selection of one or more during training. Robot fragments are still saved as independent standard LeRobot datasets according to actual action interfaces, preserving `action_schema`, tasks, and frame counts in the index; they are not combined into a single training set by directly merging different action definitions.

The images in the collection are independently verified copies; videos and numerical data are actually stored within the collection and are not linked via symbolic links to logs. Deleting the original log does not affect the training data; simply copying the entire collection during migration suffices. The original log locations in `source.json` and `index.json` are only for tracing purposes and are not required for training; the original event IDs and robot `source_event_sequences` remain unchanged.

`manifest.recording.primary: dual-v1` indicates that training data has been generated and JSON logs are preserved. `manifest.dataset_store.root` specifies the dataset collection location, with `source` referring to the shard under `sources/`. Within `manifest.datasets`, the `llm_file`, `llm_index`, and robot `path` refer to this shard, while the image paths in `samples.json` are relative to the entire collection. After training data is published and validated, the logs in the `llm/`, `robot/`, and `robot_instruction/` directories are removed to avoid retaining two copies of the training data. The interface still reads the original interactions and does not count them twice.

Concurrent experiments are coordinated by a collection lock; duplicate samples are not appended when the same `run_id` is exported again. In case of copy or validation failure, the locally exported data and original log are preserved, and retries can continue. Published shards will not be overwritten.

## LLM conversations: LLaMA-Factory multimodal format

Training data uses [LLaMA-Factory’s multimodal ShareGPT format](https://github.com/hiyouga/LLaMA-Factory/blob/main/data/README.md#multimodal-image-dataset). The internal `messages + training + metadata` wrapper is no longer the default training file.

The example illustrates the structure. An export retains the complete input, history, and original reply for that turn.

```json
[
  {
    "conversations": [
      {"from": "human", "value": "Generate an action from the observation.\n<image>"},
      {"from": "gpt", "value": "{\"actions\": [[0.01, 0.0, 0.0]]}"}
    ],
    "images": ["sources/example--run/images/image-000001.jpg"],
    "system": "Output constraints or system instructions",
    "tools": ""
  }
]
```

- `conversations[].value` is text; image locations are represented by `<image>`, corresponding one-to-one with the `images` list; image paths are relative to the root directory of the training dataset. Training replicas are independent of logs, and repeated image references within the same shard share the same file.
- Codex exports the actual prompt and the text of the parsed response; adapter-generated `act` wrappers are not used as training targets. HTTP dialogues are converted in message order, with continuous user text merged into a single round; function calls and returns correspond to `function_call` and `observation`.
- The output format, JSON Schema, and tool selection constraints provided separately in the API are converted into explicit `system` instructions, with the original values saved in `index.json`. Tool definitions are stored as a JSON string in `tools`. This is the format conversion for training, with the original request still based on interactive records.
- The final response is the goal of this training. Use `mask_history: true` and `train_on_prompt: false` to avoid treating historical responses and the input together as supervised targets.
- Token usage, role execution (planner / screen / judge), task outcomes, and original observation links are stored in `index.json`. Complete real-time interaction logs for failed tasks can also be exported, but "format valid" does not equate to a successful demonstration; further filtering by purpose is required.
- The public conversation in the Responses API is paired by request and reply. When public explanations and same-turn tool calls are present, they are saved as a `gpt` turn, with the explanation followed by a `<tool_call>` JSON; only tool calls use `function_call`. Private reasoning terms in inputs and outputs are counted only in indexing and recorded as `projection: responses_public_v1`, while the original interactions are preserved in the logs.
- Incomplete context, only adapter output, non-standard role ordering, or records without supported modes will not be mixed into the training array; the index with `row: null` is noted and explained. The original JSON remains preserved in the default `both` mode.

Add the following data settings to the YAML configuration file of LLaMA-Factory itself, and then configure the actual model, template, and training parameters.

```yaml
dataset_dir: /absolute/path/to/data/datasets/default
media_dir: /absolute/path/to/data/datasets/default
dataset: <comma-separated dataset names from dataset_info.json>
mask_history: true
train_on_prompt: false
```

The `dataset_info.json` file has been generated with field mapping, so manual registration is not required; multiple episodes are registered separately. Episodes with no valid samples are retained with empty arrays and indices, but are not registered as trainable datasets. All experiment names are registered in the same registry; during migration, the entire training set is preserved, and the two paths are updated accordingly.

The `llm`, `robot`, and `robot_instruction` fields in the collection store three types of standard training data; the `episodes` log is intended for viewing and diagnostics. In the optional `primary: training` mode, the `episodes/llm/round-*.json` files remain as internal, simplified records for the interface and are not the data entry point for LLaMA-Factory.

## Instruction-conditioned policies: align observations, instructions, and actions

The control fields, camera settings, and frequency for two types of robot data follow the same benchmark interface. The distinction lies in the language conditions and trajectory boundaries: the standard `robot` uses the original task instruction from the observed data; in contrast, `robot_instruction` sets the LeRobot task text as the raw instruction input to the strategy, rather than treating the entire model conversation, reasoning, or tool JSON as a strategy instruction.

Currently, automatic identification of the real call chain is supported, and other methods can also access through the same recording protocol.

```text
Within one decision: LLM request/response → runtime policy.run(instruction, policy)
                                          ├── policy predict_actions(instruction, observation)
                                          └── benchmark execute → robot.transition
```

Exporter validates parent-child call relationships, event ordering, model output's `policy.run` parameter, the actual instructions received by the policy, and completion acknowledgments. Only actual control frames that were executed are included in the dataset; subsequent predicted actions that were not executed are excluded. Python cells also support the flow: `LLM → python → policy.delegate → predict_actions / execute`, ensuring that the code output matches the actual execution code, and using runtime evaluation with the actual instructions passed to the policy, marked as `instruction_source=model_code`. Primitive actions, shell/python direct motion commands are not interpreted as natural language subtasks. When evidence is missing, parameters are inconsistent, or multiple responses cannot be uniquely matched, the index explicitly states the reason.

The policy skills of Harness-VLA / RPent (e.g., `pi0_pick(prompt=...)`) also record `policy.delegate`, and during export, verify the actual tool name, complete call parameters, and the original `prompt`; native tool sessions and structured Agent usage follow the same rules. All three entry points preserve the complete model response evidence.

| Entrypoint | Representing configuration | Instruction Source |
| --- | --- | --- |
| `policy.run` | EMERGE, General Harness-VLA | Model tool parameters `instruction` |
| Policy skill → `policy.delegate` | RPent / Harness-VLA's `pi0_pick` | Model tool parameters `prompt` |
| `python` → `policy.delegate` | PyRUA-Lean | The `prompt` generated after model code evaluation |

No explicit instruction or fallback to benchmark original task text is used, so only standard `robot` is generated; the Spotter's autonomous policy control and direct action primitives are not misclassified as model delegation. Supervised policy actions and intervention actions are preserved within the benchmark control boundary, including standard prior and post-observations, actual actions, and frequencies, for use by the ordinary LeRobot and UI in concatenating video streams.

Each instruction delegation is segmented independently, even if the text of two instructions is identical; segments are split further when the action interface changes or filtering steps cause gaps. During training, action windows should be sampled according to LeRobot episode boundaries to avoid treating the action of the next instruction as the target of the current one. Each segment retains the original `robouse_rsi.control_step`; video time is recalculated from the segment's start.

For example, within the same folding trajectory:

| Original control steps (including both ends) | Standard strategy task | task instruction strategy |
| --- | --- | --- |
| 0–49 | `Fold the clothes neatly.` | The complete original instruction passed to `policy.run` in the first round |
| 50–99 | `Fold the clothes neatly.` | The complete original instruction text passed to `policy.run` in the second round |

This section only describes the index relationship; the complete file saving instructions are not saved, and the explanatory text in the table is not saved. The `instruction.json` file provides information such as `teacher_model`, `teacher_role`, response events, strategy prediction calls, original event sequence numbers, control step start and end, and the full task result, enabling traceability. The original call ID is part of the traceability information; users can use the directory names such as `segment_000` in sequence to select data.

When selecting samples for imitation learning, please refer to the scoring hierarchy. The `episode_task` stores the results of the entire episode. Instruction fragments record the executed actions, and there are no separate subtask scores, so `subtask_success` is `null` and `quality` is `executed_not_semantically_verified`. If you need to demonstrate successful subtasks, annotate the trajectory separately.

The `catalog.json` in the root directory provides indices and frame counts for both `robot` and `robot_instruction`, while `dataset_info.json` serves as the entry point for model distillation. Both robot products may reuse the same physical control frames, and the number of frames cannot be added as an independent demonstration count. Training and validation sets are divided by `run_id` to prevent data leakage. Each product contains complete video, numerical, and metadata, which can be independently provided to the standard LeRobot reader.

Published shards are immutable; repeated terminations do not automatically re-restore historical data; new runs are exported according to this rule. To re-extract historical interactions, export the isolated copies of the original logs, without overwriting the published set.

## How training samples are selected from raw logs

Default `both` mode fully preserves the IK rejection, frame recovery, and maintenance steps from the original interaction records, while training data is separately filtered.

| Situation | Original JSON log | LLM Training Dialog | Robot training frame |
| --- | --- | --- | --- |
| LLM returns an action, but IK rejects it and does not execute | Preserve model calls and rejection reasons | Preserve the original request and response | Do not generate frames |
| The framework generates actions without invoking the model. | Preserve source, command, and results | No new dialogue added | Exclude confirmed framework steps |
| Rejecting or recovering feedback indeed enters the next round of model input. | retain | Preserve the actual submitted content | Feedback itself does not generate frames. |
| Model/Strategy requires waiting or maintaining grasp, and then executing | retain | Keep the model if an actual model is called | Do not filter by displacement size |

Only `generate` calls with adapter-local output and no real request/response evidence are not generated for training dialogs. For the native SDK, `next` calls with only tool-call boundaries and lacking complete model request and response are flagged with incomplete context and excluded from the training array; conversational sessions that record complete interaction evidence are exported as regular dialogs.

The robot selection filter is based on explicitly defined `action_source: harness_safety_hold`, or on framework-issued acknowledgments that correspond to the same control step and completion confirmation. Conversion records with `executed: false` are excluded. The `manifest.datasets.<episode>.robot_selection` field stores the number of candidate robots, the number of retained robots, reasons for exclusion, and the source event sequence number. The filtering process does not rewrite the original log entries nor modify the model's actual received inputs at that time.

For example, the original experiment executed "1 step frame keeping + 10 steps model end-effector control," with the training set retaining only the last 10 steps, while the original control step numbers remain 1–10. In the same trajectory, if a step has been excluded during execution, the two sides are split into different segments to prevent the training data from incorrectly interpreting the state as continuous. Observations from the execution before and after each sample still come from the original control steps, without stitching across the gap.

## Robot trajectories: record each control step

Each filtered frame is aligned to `observation_t → action_t → observation_{t+1}`. The saved data represents the actual commands received and executed by the environment, not the predicted action blocks that have not yet been executed by VLA, nor the actions proposed by LLM but rejected by IK. Separate records are saved for the executed command and the sensor-measured next state; success in execution does not imply precise arrival at the target.

| Feature | meaning |
| --- | --- |
| `observation.state` | Robot state before action execution; dimension names are in `meta/info.json` |
| `observation.images.<camera>` | RGB images from each camera at the same control step |
| `action` | action vector sent to the environment control interface |
| `next.observation.state` | Post-execution measured state |
| `timestamp` | The control time `frame_index / fps` is not included in the time for LLM waiting |
| `robouse_rsi.control_step` | Original experiment control step number; history of single-step service records uses confirmed execution sequence index |
| `episode_index / frame_index / index / task_index` | LeRobot trajectory, frame, and task index |

View the order, shape, and control interface of action fields in `manifest.datasets`. Joint commands and end-effector pose commands are saved separately; when an action switch occurs, the new segment retains the original trajectory identifier and control step offset. Joint measured positions are part of the state, while joint targets sent via IK are part of the action.

The [official LeRobot v3 writer](https://huggingface.co/docs/lerobot/lerobot-dataset-v3) stores **one MP4 per camera and actions and states in Parquet**.

- `data/chunk-000/file-000.parquet`: One row corresponds to a single control action, containing the numerical fields listed in the table; no camera images are embedded.
- `videos/observation.images.<camera>/chunk-000/file-000.mp4`: RGB observations captured before each action execution, using H.264 / YUV420P / CRF 18 encoding; frame count matches control line count. The encoding is lossy, and the `both` mode still preserves the original image files.
- `meta/info.json`: `codebase_version: v3.0`, FPS, action dimension name, camera `dtype: video`, shard path template.
- `meta/episodes/chunk-000/file-000.parquet`: episode number range, data shards, video shards for each camera, and start and end times; video position is `from_timestamp + timestamp`, and cannot be determined solely from file name or original step number.
- `meta/stats.json`, `meta/tasks.parquet`: Normalized statistics and task text indexing.

For example, 200 control steps, 25 Hz, and 3 cameras generate 200 action/state rows, and 3 segments of 200 frames each, totaling 8 seconds of video. The 10th row (zero-based) corresponds to the pre-execution image at 0.4 seconds before the action, without adding an extra observation frame, nor including the time spent waiting for the LLM in the training video. The demonstration video can include additional frames and is not required to replace the training camera stream.

After writing, validate all action values, frame counts, and timestamps for each camera video, and extract the first, middle, and last frames using the official `LeRobotDataset` to re-read them. For environments without camera observations, only numerical data is exported, and no empty video is generated. In case of encoding failure, the original record is preserved without silent downgrade to embedded image mode. Temporary PNGs are cleaned up by the official writer after video writing completes, and empty directories are also removed. The LLM-generated images may have been cropped, stitched, or compressed, so their original input versions are still preserved.

```python
from lerobot.datasets.lerobot_dataset import LeRobotDataset

path = "data/datasets/default/sources/<source>/robot/episode_000/segment_000"
dataset = LeRobotDataset("robouse_rsi/example", root=path, video_backend="pyav")
frame = dataset[0]
print(frame["observation.state"], frame["action"])
print(frame["observation.images.cam_head"].shape)  # Camera names are in meta/info.json.
```

The general benchmark codec collects data incrementally within each action block; the single-step service recording and window supervision path for RoboDojo ICL has been integrated. Custom environments must provide complete state, images, explicit control frequency, and action semantics. If control frequency is missing, observations between actions are not available, or unsupported data types are present, the compilation fails and the original recording is preserved without automatically interpolating frames or guessing FPS. The normal reading and writing of robot data does not imply that the benchmark's simulation compatibility or task success has been re-verified.

## Configure and resume export

The defaults are equivalent to the following settings.

```yaml
recording:
  mode: standard
  primary: both
  dataset_root: data/datasets/default
```

Paths are converted to absolute paths when saved to the manifest relative to the working directory of the startup command. If `dataset_root` is not set, the default dataset is `data/datasets/default`; the environment variable `ROBOUSE_RSI_DATASET_ROOT` can specify a default dataset, with explicit configuration taking precedence.

`primary` supports `both` (default, both saved), `interactions` (only JSON interactions and attachments), and `training` (only training data and simplified diagnostics; validation-removed original interactions). `ROBOUSE_RSI_RECORDING_PRIMARY` can also override this. In `debug` mode, full debugging logs are preserved, and training data is not automatically generated. Valid samples are exported for experiments that complete successfully (`completed`) or exhaust the budget (`budget_exhausted`). Subsequent runs with errors, timeouts, or interruptions are not fully excluded: only complete chunks are retained, and confirmed control fragments and full LLM interactions are preserved. Incomplete chunks, unexecuted predictions, and no-response requests are excluded from training samples. Experiments that fail immediately, lack complete chunks, or are empty are only logged; reasons for skipping are recorded in `manifest.recording.training_export`. Trajectories with `task.success=false` (i.e., tasks with zero score) can still be exported, and task success is not considered a criterion for run validity.

The `execution_selection` record for failed experiments captures the original execution state, `truncated: true`, the control step range of the preserved chunk, and the reason for the discarded frames; it does not change the `error` status to `completed`. A chunk represents an actual execution batch and is not fixed at 50 frames: for example, if a policy predicts 50 steps and execution is configured to run 10 steps, the completed 10 steps constitute one execution chunk. New run records include `action_chunk.started/finished`, which are combined with predicted boundaries, execution feedback, and completed delegation judgments; it cannot be proven that only the complete execution fragment is retained in the original log. Native direct control uses benchmark `execute` batches to determine execution. Multiple consecutive chunks with consistent control formats can still be merged into a single LeRobot segment.

Robot Inst continues to require that real model instructions be causally linked to policy inputs and executed actions; default benchmark instructions are not rewritten into sub-instructions. LLM data is collected only from complete real interactions between requests and responses, with timeouts and no responses listed as excluded reasons in indexing.

LeRobot's dependencies and simulation environment are installed separately.

```bash
uv venv .venvs/datasets --python 3.12
uv pip install --python .venvs/datasets/bin/python -r environment/training/datasets-requirements.in
export ROBOUSE_RSI_DATASET_PYTHON="$PWD/.venvs/datasets/bin/python"
```

Default to using the project's `.venvs/datasets/bin/python` environment, falling back to the current interpreter if that environment is not available; this can also be specified via environment variables. The writer runs in an independent process and does not require that each Isaac Sim / RoboCasa environment be installed with LeRobot.

If dependency or field issues cause the compilation to fail, the error is saved in `manifest.recording.finalization_error`, and the original records are preserved. After resolution, you can retry; or explicitly execute the history `interactions-v1` for historical records.

```bash
python -m robouse_rsi datasets finalize runs/<experiment>/<run>
# First export to the specified dataset:
python -m robouse_rsi datasets finalize runs/<experiment>/<run> --output data/datasets/my-study
```

Commands only process completed experiments, with identical filtering rules applied automatically and manually; multiple episodes are processed one by one. Failed or interrupted episodes can be recovered when complete chunks are available, returning `skipped` if no complete chunk exists. Recovery always preserves the original interaction and attachments, regardless of the `training` mode, and does not delete error states. All other data is stored in a temporary directory and released after official read-back validation, conforming to the manifest's specified target format. Historical interactions without target settings are preserved as JSON and generate training data. Original files remain unchanged upon failure. Completed experiments cannot be further appended with events; a new experiment must be initiated instead.

`datasets finalize` is idempotent; it will repeat execution on the current format without error. If already finalized data is used in an unsupported training format, it will explicitly report an error and preserve the source file without automatically rewriting or upgrading published samples.

Local training export in the current format can be published using this command set. Published sets are not automatically copied or moved when a different `--output` is passed again; a full copy of the set must be performed and the log `manifest.dataset_store.root` updated to allow interface location. For independent training, only the new set path is required, and no retention or modification of the log is needed.

## Fine-tune with the exported dataset

[LLaMA-Factory + Qwen3-VL LoRA Guide](../../docs/finetuning.md) provides an independent environment, configuration, complete context pre-check, and command for adapter reload. Training uses the `dataset_info.json` and images directly from the collection, without reading the original logs.
