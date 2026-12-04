# Experiment record format

This reference describes the on-disk layout and event fields. For a step-by-step investigation, see [Inspect a failed episode and export its records](../../docs/records/inspect-episodes.md).

Default to create results directory structure in the root directory as `<experiment_name>/<time-seed>/`; use `ROBOUSE_RSI_RESULTS_ROOT` to specify the root directory, see [Experiment Naming](NAMING.md).

During execution, model calls, actions, and feedback are continuously written to JSON, while images and other attachments are saved independently. When a run finishes, the default exporter collects eligible conversations and executed trajectories. The `manifest.json` records the export location or failure reason, and the viewer always reads the original interactions. [Dataset formats and export rules](DATASETS.md)

Original records retain IK rejection, recovery, and frame-holding steps. Trajectory exports omit unexecuted commands and confirmed frame-holding actions according to the [selection rules](DATASETS.md#which-records-are-exported). Model dialogue samples are drawn from recorded requests and responses.

`recording.primary: both` is the default value; `interactions` only saves the interaction layout for this page, while `training` is retained only after validation, with the exported dataset and simplified diagnostics. In `debug` mode, automatic dataset export is disabled. Interaction files are still formatted JSON per call, without generating JSONL or formatted copies.

The manifest records the Git commit and the status and SHA-256 of changed source files under `robouse_rsi/`, `environment/`, and `pyproject.toml`. Set `recording.capture_source: true` to also save the current contents of changed text sources. Sources with recognized credential patterns are omitted. Deleted files and symlinks have status only. The default applies in all recording modes. Before sharing a run, review any source attachments you explicitly included.


The event contract remains `schema_version: "1.0"`; the `manifest.json` entry `recording.storage: interactions-v1` indicates the new storage layout. Interactions are categorized into LLM, Policy, Benchmark, and Runtime, with functional roles stored independently in the `role` field.

```text
runs/<run_id>/
├── manifest.json                 # Version, code source, recording mode, and episode list
├── config.yaml                   # Effective configuration with credentials redacted
├── result.json                   # Overall run status, scores, and statistics
├── episodes/<episode_id>/
│   ├── result.json               # Outcome of this attempt
│   ├── llm/000001-generate.json        # Inputs, outputs, and usage for one model call
│   ├── policy/000001-predict_action.json     # Observations and actions for one policy call
│   ├── benchmark/000001-observe.json  # One environment call and its return value
│   └── runtime/000001-episode_started.json   # Runtime events outside a service call
├── artifacts/
│   ├── images/                   # Images, deduplicated by content digest
│   ├── arrays/                   # Lossless NPY arrays
│   ├── binary/                   # Other binary attachments
│   └── code/                     # Source code and diff snapshots
├── products/                     # Publishable experience, skills, recipes, and datasets
├── media/                        # Video and frame-to-control-step mapping
├── diagnostics/<episode_id>/     # Redacted process logs for failed, interrupted, or incomplete episodes
└── debug/                        # Temporary SDK and process files retained only in debug mode
```

Within each episode and log category, files receive names such as `000001-operation.json` in order of creation. Events sharing an `operation_id` are merged into one file. Standalone events also use a sequence number and event name. For ordering across categories, use the event’s `sequence`. File numbers do not indicate completion order or robot control steps. Start, request, response, and completion events share the operation’s input/output record.

## Inspect a single interaction

Open directly the `episodes/<episode_id>/llm/*.json` file. The top part contains the model input and output, while the `events` section at the end records the call process and associated events.

| Field | Content |
| --- | --- |
| `category / operation / role / status` | Interaction objects, invocation methods, functional roles, and states |
| `input` | This round's input: `instructions` is the instruction, `messages` is the ordered list of complete messages; if no public request is reported, save the call input |
| `adapter_input` | Save only if the adapter input differs from the public request |
| `output` | This round's output; when the interface returns multiple text strings or multiple tool calls, place them in the `items` field. |
| `usage` | Interface report usage; if not provided, do not invent counts |
| `model / duration_ms / error_type` | Save the model, elapsed time, and error type when observations are available |
| `events` | Original event order, time, association identifier, and field binding |

Text and JSON objects are embedded directly, without truncation, and no jumps to hash-named text attachments are required. The protocol retains the string form of JSON strings, including whitespace and types; no parsed copies are saved. The interface can expand its content in memory. Binary data such as images and arrays are preserved as relative references to the experiment root directory, allowing access to the files even after moving the entire directory.

Same call input and public request, same model response and return values, are stored only once in the file; `events[].bindings` points to the same top-level field in the file, restored by a unified reader. These bindings do not require opening another file. The model interface originally named `input` / `output` message fields have been renamed to `messages` / `items` to avoid `input.input` and `output.output`; the trailing `field_aliases` store reversible field mappings, allowing the reader to restore the original protocol without copying content, rewriting message body, or modifying tool parameters. The complete context submitted in each round is preserved separately, ensuring each file can be independently read; images and arrays are deduplicated based on content summaries across rounds.

Tool execution records are saved once per category. When the interface reads them, it retrieves the actual response by calling the ID to link it back to the model conversation, and does not copy the tool log for display. The native SDK's cumulative token usage is preserved in its notification events and cannot be treated as consumption per each `next()`. The complete internal context of the SDK is not forged. The aggregated usage is based on the official `usage.reported` / `response.received` records, and each call is counted only once. Copies in `cache` and `codex_transport` do not contribute to the sum. The SDK's cumulative usage is based on the last valid report for each service and session, not on the number of notification events or `next()` calls. `usage_observations` represents the number of independent calls or the total number of sessions included in the statistics.

## Read and write current and legacy records

The file is encoded in UTF-8, uses two-space indentation, and ends with a newline. Writes are executed within a process lock, using atomic replacement of temporary files in the same directory; if the write fails, the original file remains intact, and the temporary file is not used for reading. Sequential numbering is updated atomically. When reading a real-time snapshot, a shared lock is used to prevent concurrent updates from causing cursor skips; the cursor only returns newly added events and does not duplicate already read calls.

Calls that complete only update their own files; unrelated calls are not rewritten. At the end of an experiment, calls that have not yet returned are marked as `interrupted` or `incomplete` and are not presented with output. Internal counting, association, and deduplication states such as `.recording.lock`, `.recording-sequence`, `.recording-index`, and `.artifact-index.json` or `.artifact.lock` are not part of the log output. Attachments are named with filenames such as `image-000001.png`, `array-000001.npy`, `source-000001.txt`, and are numbered sequentially within their respective directories based on the first save order. SHA-256 hashes are stored in the reference metadata for validation and deduplication, with identical content sharing a single file.

Historical JSONL and attachments remain compatible for reading, without automatically modifying existing experiments. Explicitly appending to historical runs preserves their JSONL layout, but no longer generates read copies automatically. The reader directly uses historical JSONL or the current interaction file, without relying on additional read copies.

Change the log and attachments of completed experiments to sequential naming.

```bash
python -m robouse_rsi organize-records runs/<experiment-name>/<time-seed>
```

Rewrite JSON/YAML references and unpublished dataset export references within the command log; published datasets are independent snapshots and do not undergo renaming upon log rewrites, preserving event ID, timestamp, call content, and LeRobot Parquet files. After validation of the temporary directory, replace it; if an error occurs, the original directory remains unchanged. The interface cursor is reset to load the new link. Running experiments are not modified, and previously updated experiments are re-executed without further changes.

To organize and classify old attachments, run:

```bash
python -m robouse_rsi organize-artifacts runs/<run_id>
```

This is a historical attachment organizer, not a new format conversion command. It validates and replaces completed experiment directories, preserving the original directory in the same level under `.artifact-backups/`; running experiments are rejected for migration.

## Usage

Agent configuration and the outer configuration for exploration can be specified:

```yaml
recording:
  mode: standard
```

- `standard`: Save public interface input/output, execution evidence, and necessary attachments. Temporary inference files are stored in the system's temporary directory; they are cleaned up after normal completion. In case of failure, interruption, or incomplete execution, the `.log` process log is first obfuscated and saved to `diagnostics/<episode_id>/<workspace>/`, followed by clearing the cache. Logs for different subprocesses are saved separately to avoid name conflicts; no additional copies of requests, images, or SDK JSONL are made.
- `replay`: Preserves the complete `execution_trace` provided by the adapter, including sensor data from each control step. Does not acquire state checkpoints that the simulator does not support.
- `debug`: Preserve the complete execution trace and the original SDK/service working directory.

ICL and specialized evaluation access can use `ROBOUSE_RSI_RECORDING_MODE=standard|replay|debug`. Original benchmark-generated native results or videos may reside in their respective directories and should not be mistaken for unified results. Diagnostic reports generated during benchmark validation or resource preparation are not part of the task evaluation results.

Current access: General Agent, RoboDojo Agent host, exploration outer loop, native window supervision, ICL startup and logging, direct policy evaluation CLI, and specialized CLI for RoboCasa / tracked / targeted / branching evaluation. An independent Python `EpisodeRunner` can inject a `recorder`; pure algorithm evaluation functions still allow disabling the recorder. Legacy paired shell experiments' batch management and native third-party file access remain with their respective tool protocols.

## Events and relationships

Four log types share `core.recording.ExperimentEvent`:

| Field | meaning |
| --- | --- |
| `schema_version / run_id / episode_id` | Format version, run, and one attempt |
| `event_id / sequence / timestamp` | Unique event, global write order, UTC time |
| `category / event / role` | Interaction objects, event types, functional roles |
| `operation_id / parent_operation_id` | The start, completion, or failure of the same operation, as well as higher-level operations |
| `links` | Extended association, such as observation and memory selection references |
| `data` | Each event-specific field |

`call.started` is written before invocation and `call.completed` or `call.failed` on return. The event API retains the `input_ref / output_ref` field names. New records inline values and use attachments for binary data such as images. Service calls also record the service name, model configuration, session, and arguments. For streaming SDKs, use the visibility marker to distinguish adapter inputs from requests exposed by the SDK.

Save the actual input submitted via Chat HTTP, Structured Chat, and Codex CLI to `request.submitted`. Native tool sessions save the initial input, successive tool feedback, and SDK-reported completion events. ICL preserves the complete ordered request sequence and actual action receipts, with image deduplication and text fully inline; gap does not delete underlying execution evidence. When ICL's launcher captures an exception, it also records `runtime/experiment.failed`, containing sanitized exception information, stack traces, and subprocess return codes.

`sequence` gives log write order. To locate an asynchronous screening result, use the window that was reviewed. SDK calls such as `next` can involve multiple internal inference rounds. Usage fields cover observable activity only; an unknown cost remains unknown.

## Results

Results are uniformly included:

- `execution`: Execution status and reason, such as `completed / error / interrupted / budget_exhausted`.
- `task`: Native task evaluation, source, and details. When no score is provided, `success: null`. The `score` is preserved as an explicit score, or mapped from the specification `EpisodeResult.metrics.episode_score`, without fabricating a score based on success flags.
- `metrics`: observed call count, failed call count, control steps, usage, and method-specific metrics.

An agent's self-reported completion does not replace benchmark scoring. The entire experiment's `task.success` is aggregated as `any_success`; comparisons should use `scored_episodes / successful_episodes`, and should not treat a single success in multiple trials as a single success rate.

Experience releases require audit / recipe files to be saved in `products/<episode_id>/`. The recipe includes an independent array attachment for publication; this is a portable product, not a repeated memory snapshot per episode.

## View and extend recordings

```bash
python -m robouse_rsi ui runs/<run_id>
python -m robouse_rsi analysis status runs/<run_id>
python -m robouse_rsi analysis summarize runs/<run_id>
python -m robouse_rsi analysis visualize runs/<run_id>
```

`ui` opens the [live trajectory viewer](../ui/README.md). It incrementally reads all four log categories and provides role filters, expandable inputs and outputs, and access to recorded images and videos. It reads raw records directly and can run before `visualize`.

The new `visualize` command is used for offline export of `visualization/timeline.json`, which includes event indices, results, and video paths. The old ICL directory still uses the original video and trajectory visualization.

```python
from robouse_rsi.evaluation.records.experiments import events, resolve_artifact

rows = events("runs/<run_id>", category="llm")
request = next(row for row in rows if row["event"] == "call.started")
original_input = resolve_artifact("runs/<run_id>", request["data"]["input_ref"])
```

`ExperimentRecorder.close()` generates a unified robot-side preview of multiple cameras before exporting conversations and trajectories, independent of ICL, end-effector planning, or supervised methods. It prioritizes reading the `robot.transition` from the benchmark, using the actual control frequency, and concatenates initial observations, observations after each control step, and the final frame, deduplicated by control steps. Only when no step-by-step recording is available does it fall back to sparse `observe` records. The file `media/<episode_id>/frames.json` stores camera order, frame-to-control-step mapping, source events, and time baseline. The manifest's `media` declaration serves as the entry point for displaying the media. RoboDojo consistently arranges the robot in the order of head, left wrist, and right wrist. Any changes to camera configuration or control frequency in the trajectory will explicitly trigger an error, with no silent merging of inconsistent data.

UI defaults to a concatenated preview of the same trajectory; LeRobot v3 trajectories preserve independent raw camera streams, robot states, and actual actions. Different methods share a common recording structure, but joint targets and end-effector targets for different actions are still explicitly distinguished via `action_schema`. When observations are missing steps, the actual step number is retained without interpolation or frame filling; video does not include wall-clock waiting time due to model inference, and video encoding relies on `imageio-ffmpeg`, which is included in the runtime installation.

Reader checks attachment path and summary. The `events(..., resolve=True)` method can expand attachments, but large images/arrays may consume memory; the interface should load attachments on-demand.

Events and file contracts are in [core/recording/](../core/recording/); writing occurs in `runtime/recording/writer.py` and `runtime/recording/interactions.py`; unified reading is in `evaluation/records/interaction_records.py`, and both offline analysis and real-time interface reuse it. Historical artifact organization is handled by `runtime/recording/artifact_migration.py`. The integration layer reports public requests and responses via `core.recording.record_evidence()`, without directly creating experiment directories. New algorithms continue to be recorded through the runtime layer, requiring no separate design of logging formats.

Logging, recording, and post-processing implementation: `runtime/recording/writer.py` handles the write lifecycle, `artifacts.py` manages attachments, `interactions.py` handles single-turn interactions, and `finalize.py` coordinates media generation and dataset export after completion. Atomic JSON writing and sensitive field obfuscation are located in `utils/json_io.py` and `utils/redaction.py`, while media and dataset modules do not require reverse dependencies on the recorder.

The exporter accepts the current dataset format. If an older export is unsupported, it reports an error and preserves the source records and data. Finalizing the same supported export again is idempotent.
