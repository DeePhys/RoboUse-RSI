# Run supervised episodes on RoboDojo

This workflow causes the Pi0.5 to execute actions, while the LLM checks task progress via a window. If risk appears repeatedly, the LLM uses the current observation to determine whether intervention is needed. RoboUse-RSI then executes limited repair primitives, returns the strategy, and rechecks it. Execution, screening, and judgment are distinct roles; screening and judgment can share a model service.

Spotter's short/full context, 1-shot, and no screener conditions are detailed in [Experiment Configuration](EXPERIMENTS.md). This page provides the underlying supervised entry point; for method configuration, see [Spotter](../../methods/spotter/README.md). RoboCasa/RoboTwin use a separate entry point [here](README.md), and parameters cannot be mixed.

## Start an episode

All commands are executed in the project root directory. RoboDojo simulation dependencies must be installed and task assets prepared, see [Environment Setup](../../../environment/README.md). Additionally, a Pi0.5 weight, PaliGemma tokenizer, model environment, and a logged-in, internet-connected Codex CLI are required locally.

If the Pi0.5 independent environment has not been prepared, first prepare FlashVLA using `environment/sources/model-sources.json`, then run `bash environment/install-pi05.sh`. This script installs dependencies without downloading weights. The checkpoint in the model configuration must match RoboDojo and ARX X5.

### 1. Start the policy service

Check the local path and port in the model configuration (external resource `robouse_rsi/config/models/pi05_flash_robodojo.example.json`).

| Configuration Options | Example values | meaning |
| --- | --- | --- |
| `settings.weights` | `data/checkpoints/pi05-robodojo-step50000` | local checkpoint directory |
| `settings.tokenizer` | `data/tokenizers/paligemma` | Downloaded tokenizer |
| `settings.horizon` | `10` | Number of actions returned by each policy call |
| `port` | `19120` | Policy server port, consistent with the `--port` parameter in the simulation command. |

Run in the first terminal:

```bash
HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 .venvs/pi05/bin/python -m robouse_rsi.cli.main serve policy \
  --config "${ROBOUSE_RSI_ASSETS}/robouse_rsi/config/models/pi05_flash_robodojo.example.json"
```

Waiting for the model to load the service. The offline switch only affects the local policy service; the supervised model still requires network connectivity.

### 2. Configure the screening and judging models

Use a new result directory for this trajectory. Have both agents use `xhigh`, and adjust them separately according to experimental requirements.

```bash
mkdir -p runs/my-supervised-trial
cat > runs/my-supervised-trial/reviewer.json <<'JSON'
{
  "services": {
    "gpt": {
      "adapter": "codex_structured",
      "settings": {"model": "gpt-6-astra"}
    }
  },
  "bindings": {
    "screen": {
      "service": "gpt", "operation": "generate",
      "profile": {"effort": "xhigh"}
    },
    "judge": {
      "service": "gpt", "operation": "generate",
      "profile": {"effort": "xhigh"}
    }
  }
}
JSON
```

The `screen` command only outputs risks and reasons, while `judge` outputs "continue," "fix," or "stop." Shared services do not imply shared conversation history; each request is reassembled from the current evidence and memory. The telemetry length and number of judge history images retained can be configured via `supervision.history`.

When `--reviewer-config` is not specified, the default values are `screen=`medium` and `judge=`xhigh`, with the model specified by `--review-model`. When a configuration is provided, the service and model are governed by the configuration file. Screening must be enabled by providing both `screen` and `judge`; if screening is not enabled, only `judge` can be provided. This entry supports JSON and YAML formats.

Configuration can include `method: {name: window_supervision, settings: {screening: true, screen_every: 1, verify_repairs: true}}`, which controls whether screening is enabled, how often the window screening occurs (every 1 window), and whether repairs are verified. The following description of execution order refers to the default settings; for extended options, see [Methods Guide](../../methods/README.md).

To conduct a no-screener experiment, set `screening: false, judge_without_screen: true`, so each execution window directly enters the judge, and after repair, the window is still restricted to validation only. Only setting `screening: false` preserves the original meaning of "disable supervision."

Roles can bind different services, and adapters must support the contract `prompt / images / schema → structured JSON`. `structured_chat` connects to Qwen, with `enable_thinking: false`; `structured_responses` connects to GPT Responses; `codex_structured` uses the local Codex. Calls must provide the address, model, and credentials matching the selected service. `chat_http` has a different message contract and cannot be directly replaced.

### 3. Start the simulator and supervision loop

First, follow the [Environment Guide](../../../environment/README.md) to prepare Python 3.11 / Sim 5.1, then run it in the second terminal. The `.venvs/robodojo-cloth` can be replaced with the `.venvs/robodojo` in the example. The `OMNI_KIT_ACCEPT_EULA=YES` indicates that you have accepted the NVIDIA license terms; the `PATH` is used to let the simulation locate the video encoding tools in the virtual environment.

```bash
PATH="$PWD/.venvs/robodojo/bin:$PATH" OMNI_KIT_ACCEPT_EULA=YES \
.venvs/robodojo/bin/python -m robouse_rsi.cli.main serve robodojo \
  --task general_pickup --seed 0 --layout 0 \
  --data-root data/robodojo \
  --results-root runs/my-supervised-trial/trajectory \
  --policy-name Pi05_GPT_xhigh --port 19120 \
  --rollout supervised --max-steps 200 --window-chunks 1 \
  --reviewer-config runs/my-supervised-trial/reviewer.json \
  --enable_cameras --headless \
  --kit_args "--enable isaacsim.replicator.behavior --enable isaacsim.sensors.camera"
```

Each policy chunk is set to 10 steps, and each screening window contains one chunk, so typically one step is executed per window. The `--window-chunks` option does not modify the strategy's `horizon`. Windows may be incomplete due to environment termination; the control step count for the repair primitive is also not fixed.

`--max-steps` counts toward both the policy and repair steps, and only tightens the original benchmark limit. The task may end before the limit is reached. Each trajectory must use a new directory; the model call directory will not overwrite existing directories. After simulation ends, the independent policy service runs in the first terminal and can be stopped independently.

## Screen, intervene, and review

```text
Pi0.5 predicts actions → environment executes one window → record interaction in memory
  → screen checks before/after images, state, and recent summaries
  → two consecutive windows with risk >= 7
  → pause the policy and get a current observation → judge
      continue → resume the policy
      stop     → end the episode and obtain the benchmark score
      repair   → validate plan and budget → execute primitives on the main thread
               → save feedback and discard pending policy predictions
               → execute one more policy window → judge reviews the repair
               → resume the policy or stop
```

Screening runs in the background and is limited to executing up to one window ahead of the current strategy. Once the boundary is reached, the system waits for screening results. The screening thread only processes replicated evidence and does not invoke simulation. Decisions and repairs are based on the current state rather than directly executing plans on previous screening frames.

For example, if the first and second screening windows are 30–40 and 40–50 steps respectively, and the strategy has already reached step 60 during the second alarm, the expert is viewing images at steps 50 and 60. The decision to repair is made at step 60, rather than reverting to step 50. No scene rollback occurred throughout the process.

After a repair, the runner calls the policy’s `reset()` to discard pending pre-intervention predictions. The simulator stays in its current state. The policy acts on a fresh observation. The next window goes straight to the `judge` for review, skipping screening. Allowed responses are `continue / stop` with an empty plan. A `continue` verdict permits the policy to proceed; it does not certify that the repair succeeded.

### Budgets and configurable limits

| Project | Current value / Constraint | Configuration files |
| --- | --- | --- |
| Strategy Action Count | Example: 10 steps per chunk | Strategy configuration `settings.horizon` |
| each supervised window | Default: 1 chunk | CLI `--window-chunks` |
| Screening upgrade conditions | Default: 2 consecutive `risk >= 7` triggers a reset; low-risk clears the consecutive count. | reviewer.supervision.confirm_windows / risk_threshold |
| background lead | `bounded: true` — up to 1 window ahead; false — synchronously waits | reviewer's `supervision.bounded` |
| Number of trajectory intervention attempts | Construct default 2 times, method configuration can be overridden | reviewer's `supervision.max_interventions` |
| Single repair | At most 4 primitives and 40 control steps | `config/execution/control/supervision.py` |
| primitive | `nudge / rotate / gripper`, with an explicit choice of arm | Decision schema and execution bridging |
| Translation: Translation / Rotation Amplitude | Vector norm at most 0.05 m / 0.35 rad | Shared repair constraints |
| Total Steps | benchmark upper limit and the smaller value of `--max-steps` | Simulation Entry Point |

`nudge` takes a world-frame displacement and `rotate` takes a world-frame rotation vector. For `gripper`, use a zero `delta` and `open / close`. The other arm holds its measured joint state. IK or servo failure, an empty grasp, or overshoot can stop the plan early. A primitive can consume multiple control steps.

After the number of attempts has been exhausted, screening and determination can still be performed, but new repair suggestions will be blocked, and the strategy will continue to execute. No new repairs will be executed when the episode ends. Model calls that timeout, return invalid responses, or encounter service errors will be saved for diagnostics and terminated, and will not be discarded as low-risk or task failure.

The RoboCasa/RoboTwin `supervise` command has its own `--action-budget` and `--max-interventions` settings. Use the budget options for the selected entry point.

## Model inputs and memory

| Agent | Current evidence | output |
| --- | --- | --- |
| `screen` | Window start/end steps, task instructions, robot states at both ends, two camera panoramas, recent interaction summaries | `risk` (0–10) and `reason` |
| `judge` | Current state, recent interaction start point, the two images, recent summary, screening trigger result; add historical judgment and demonstration according to configuration | `verdict`, `reason`, `plan` |
| Post-repair review | Fixed strategy window evidence, recent summary, `verification=true` | `continue / stop`, empty plan |

The image contains a head and two wrist cameras, with the viewpoint and step count identified by labels in the figure. The model provides the visible body state, including joint angles, end-effector poses, and gripper status; the success predicate, score, and hidden object poses for the benchmark are not included in these prompts.

This path uses `InteractionMemory()` to store the complete policy window, repair interactions, and zero-action judge annotations. When no history options are configured, `recent_memory` still takes the most recent 6 interaction summaries, with fields `start / end / source / executed / feedback`. The `supervision.history.telemetry_chunks` parameter can modify this length; for regular policy windows, the `feedback` field is empty, while repair interactions include execution feedback. Screening and judgment are also recorded in event and call files.

When `keep_recent_turns > 0`, the judge receives images and decisions from the first turn and recent turns, with older turns truncated; the screen does not receive the judge's history or demonstrations. This option does not use ICL time sampling or GAP, and does not send the full strategy action array. Context is retrieved from a unified memory within the process, and `memory.json` is the exported file at the end. Select the corresponding model in the UI to check the actual evidence retained.

## Results and output files

Run the above directory:

| Position | Content |
| --- | --- |
| `trajectory/supervision/result.json` | Termination reason, control steps, window count, intervention count, model call count, memory unit count, and task success |
| `trajectory/supervision/events.jsonl` | `policy_window / screen / judgment / repair / verification`, budget, error events |
| `trajectory/supervision/NNN-screen/`, `NNN-judge/` | `prompt.txt`, `schema.json`, `output.json`, `call.json`, image and model diagnostic logs |
| `trajectory/supervision/observations/` | Robot state JSON with step numbers and camera puzzle |
| `trajectory/supervision/memory.json` | Unified Strategy and Repair via `MemoryUnit` Export |
| `trajectory/supervision/bindings.json` | This episode describes the role binding and operations. |
| `trajectory/eval_result/` | benchmark native `_result.json` and camera video streams |

`NNN` is a shared model invocation number used for screening and judgment, not for control steps; the rechecked results are saved in `NNN-judge/`. The `feedback.ok=true` flag only indicates that the repair plan execution feedback is normal and cannot replace the scoring of benchmark tasks.

Generate local video, keyframes, and screening curves

```bash
.venv/bin/python -m robouse_rsi.cli.main analysis supervision runs/my-supervised-trial
```

Parameters are the parent directory containing `trajectory/`. The output is located in `visualization/`, including `three-cameras.mp4`, `keyframes.jpg`, and `screening.png`, and generates `summary.json`. The video is synthesized from recorded observation frames and does not represent the actual wall-clock time. Adding `--audit` will invoke the model for post-processing review; it is not part of the online screening and will not modify the original actions or scores.

## Implementation and extension points

| Responsibilities | File |
| --- | --- |
| Window execution, asynchronous resources, memory, and return | `runtime/runners/window_supervision.py` |
| Evidence and hints assembly | `context/assembly/screening.py` |
| Replaceable window flow | `orchestration/workflows/window_supervision.py` |
| Screening output and risk gatekeeping | `evaluation/detection/window_review.py`, `orchestration/rules.py` |
| Decision, Planning Validation, and Review Constraints | `orchestration/recovery/planning/window_review.py` |
| Structured model invocation | `integrations/providers/codex_structured.py` |
| Primitive calls and actual simulation actions | `execution.tools.ModelAPI.execute_plan`, `execution/recovery/robodojo_supervision.py` |
| Loading and inference for Pi0.5 model | `integrations/models/pi05_flash.py` |

RoboUse-RSI orchestrates the run. External packages supply models and benchmarks; the runtime does not import the Spotter or RoboICL method packages. Native repair supports windowed policies only. VLA-delegated repairs, multi-turn interactive repair planning, online experience learning, full pixel back-projection plans, and background supervision of arbitrary agent graphs are outside this entry point.
