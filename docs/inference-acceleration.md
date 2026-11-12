# RoboScope Kit inference acceleration

OpenRSI uses [RoboScope Kit](https://github.com/MINT-SJTU/RoboScope-Kit) to share a
policy process across native RSI workflows and coordinate concurrent evaluation.
The integration targets model lifetime, request transport, and evaluation throughput.
It does not claim faster model kernels, quantization, compilation, or a changed Pi05 model.

## Installation

The supported package is `roboscope-kit==0.8.0b33` (Python 3.11 or newer). Its source
fallback is the exact revision `9174d1b6fb557c0285deb4b3d7d28cc66e2f4ba4` of the upstream
repository, with the package under `packages/roboscope-kit`.

Run the installer for each interpreter that imports the integration:

```bash
bash environment/setup-roboscope.sh
bash environment/setup-roboscope.sh .venvs/reference-policy/bin/python
OPENRSI_SETUP_NATIVE_FFMPEG=1 bash environment/setup-roboscope.sh .venvs/robodojo/bin/python
```

The default interpreter is `.venv/bin/python`. The installer requires an existing
virtual environment with its validated NumPy version. It installs Kit without
dependency resolution, installs MessagePack only when missing, and checks that
Torch, torchvision, NumPy, Triton, and NVIDIA package versions remain unchanged.
It does not change RoboDojo sources or install another simulator. Environments
that inherit simulator packages still need Kit available to their own interpreter.

Native RoboDojo evaluation invokes `ffmpeg` by name. The optional environment
flag above creates a missing `bin/ffmpeg` link to the binary already bundled with
`imageio-ffmpeg`; existing executables are preserved. Episode `PATH` includes the
selected simulator and policy interpreter directories, plus `machine.bin_paths`.
Set `machine.benchmark_root` to the RoboDojo source checkout containing
`env/global_configs.py` and `third_party/IsaacLab`; it is exported as `ROBODOJO_ROOT`.
It defaults to `machine.data_root` for installations that keep source and assets together.

Before claiming queue work, both normal runs and dry runs import the selected
methods' dependencies in their actual interpreters, discover Isaac packages
without booting them, and check FFmpeg and the benchmark source tree. A missing
dependency stops the comparison before episodes are consumed. The local model
environment needed these additional packages for the non-VLA methods:
`h5py==3.16.0`, `transforms3d==0.4.2`, `httpx==0.28.1`, `httpcore==1.0.9`,
`anyio==4.14.2`, and `h11==0.16.0`. They were installed only where missing with
`--no-deps`; existing Torch and NumPy versions were preserved.

Kit's upstream benchmark runner is a separate integration: its RoboDojo manifest
requires Kit's simulator patches and `XPolicyLab/policy/RoboScopeKit/deploy.py`.
The OpenRSI acceleration comparison retains OpenRSI's existing benchmark host,
task scoring, and native method execution. Installing this transport does not
make an unpatched RoboDojo checkout an upstream Kit benchmark runtime.

## Method scope

The comparison includes the existing eight reference workflows: RoboICL, Spotter,
RPent / Harness VLA, RoboProbe, HexaShell, PyRUA-Lean, EMERGE, and EmbodiedEvo.
Each retains its own planner, tools, observations, action contract, memory, and
recording. Method names denote the existing OpenRSI integrations, whose reproduction
limits are described in the [paper acceptance baseline](rsi-paper-acceptance.md).

The evaluator selects `emerge_policy_robodojo.yaml`, the verified-policy EMERGE
preset, rather than the explicit multi-role orchestration preset. For EmbodiedEvo
it adapts `embodied_evo.example.json` to one attached RoboDojo Playground run with
fresh knowledge storage and the instructions from `embodied_evo.robodojo.example.json`.
The native host supports same-scene reset for rigid objects; cloth/fluid reset
is unsupported. The evaluator does not schedule a full Playground/Freeze/Test
campaign. Throughput results therefore cover these selected
presets, not every capability of the integrated methods. Keep the same preset in
both arms when adding a different workflow to the comparison.

Only methods and configurations that call a VLA use the shared Pi05 service.
RPent and EMERGE delegate VLA subtasks; Spotter supervises a frozen policy;
PyRUA-Lean can enable policy delegation. RoboICL, RoboProbe, HexaShell, and
EmbodiedEvo can operate through LLM actions or code without Pi05. Their inclusion
measures end-to-end workflow throughput and does not imply that Kit accelerates
their external LLM provider. Preserve whether policy delegation is enabled in
each comparison arm.

A shared model does not imply shared episode state: reset, task instruction,
random state, and request identity must remain scoped to the caller's episode.
Queued concurrent requests must not reorder actions within an episode. Kit's
batch API alone is not evidence of a vectorized model implementation; report
native model batching only when the adapter actually implements it.

## Comparison protocol

Both arms use the same Kit RPC integration and policy weights:

| Arm | Evaluation scheduling | Policy lifetime |
| --- | --- | --- |
| Baseline | Serial cases | A private policy service for each case that needs it |
| Accelerated | Concurrent cases through a bounded queue | One shared Pi05 service |

This comparison measures the combined effect of shared model lifetime and
concurrent scheduling. It does not isolate Kit RPC against the earlier transport,
or attribute all elapsed-time changes to model inference. Record the requested
and actual concurrency; GPU memory can limit a machine to one simulator even
when requests share a policy service.

The local 24 GB GPU configuration keeps SAM3 on CUDA and limits methods that
load SAM3 to one simulator (`sam3_workers: 1`). It also caps VLA methods at one
simulator (`policy_workers: 1`): measured native simulator memory is about 8 GiB
and Pi0.5 occupies about 7.4 GiB, leaving too little margin for two simulators.
Methods without either model request two workers (`workers: 2`). Both arms use
the same SAM3 model and device. For a method capped
at one worker, any improvement from the accelerated arm must come from the
measured service lifetime and overhead; there is no simulator overlap to claim.

Match tasks, layouts, seeds, model versions, prompts, method budgets, memory
snapshots, and scoring in both arms. Keep cold startup, model load, policy request
latency, simulator execution, and total wall time distinguishable where measured.
Report per-method success and execution status alongside throughput. A timeout,
policy failure, missing recording, or incomplete counterpart is not a successful
timing sample. Do not infer speedup from a dry run or an unfinished comparison.

## Running and reporting

The supplied [local configuration](../openrsi/config/experiments/acceleration_8methods.local.json)
uses the existing Pi05 checkpoint, SAM3 checkpoint, RoboDojo assets, and Codex
binary under `/home/xiongzx/projects`. It compares all eight methods on
`stack_bowls`, seed 0, layouts 0 and 1, with a 200-step budget and up to 20 model
decisions. That is 32 episodes across two arms, a small throughput comparison
rather than a full task-suite success-rate evaluation. The model is
`gpt-6-astra` with `medium` reasoning in both arms.

Run these commands from the repository root. Edit the `machine` paths and
`policy.settings` when moving to another machine. Use a fresh `output` directory
for a changed configuration; the original HarnessVLA output remains separate.

### Acceleration switch

Use `--acceleration on` or `--acceleration off` to evaluate only the selected
mode. The same optional top-level configuration field is `"acceleration": "on"`
or `"acceleration": "off"`. The CLI overrides the configuration file. If neither
specifies a mode, the default is `compare`, preserving the existing paired run.
`--acceleration compare` explicitly requests both arms.

| Selection | Cases executed | Scheduling and model lifetime |
| --- | --- | --- |
| `on` | Accelerated arm only | Configured parallelism, bounded by `workers`, `policy_workers`, and `sam3_workers`; one Pi05 service per method phase where used |
| `off` | Baseline arm only | One worker; a private Pi05 service per episode where used |
| `compare` (default) | Both arms | Alternating arm order across methods, with paired speedup reporting |

For the supplied eight-method, two-layout configuration, `on` and `off` each
run 16 episodes; `compare` runs 32. Turning acceleration off disables shared
model lifetime and concurrent episodes in this evaluator. Both modes still use
the Kit queue/RPC integration and require its dependencies. This option applies
to `evaluate acceleration`; it does not change ordinary native launch commands.
Model weights, precision, method budgets, and scoring are unchanged by the switch.

```bash
# Enable acceleration, using a fresh output directory.
.venv/bin/python -m openrsi evaluate acceleration \
  --config openrsi/config/experiments/acceleration_8methods_retest.local.json \
  --acceleration on --output runs/acceleration-on --dry-run

# Disable acceleration, using a separate output directory.
.venv/bin/python -m openrsi evaluate acceleration \
  --config openrsi/config/experiments/acceleration_8methods_retest.local.json \
  --acceleration off --output runs/acceleration-off --dry-run
```

Remove `--dry-run` to start the selected run. `--output` overrides the configured
directory. When using YAML (including generic `launch` recipe options), quote
the values as `acceleration: "on"` or `acceleration: "off"` so YAML does not parse
them as booleans. Only the strings `on`, `off`, and `compare` are accepted.

A single-mode run can finish successfully without a comparison arm. Its report
records `acceleration`, `requested_modes`, and `single_mode_run`; speedup and
time reduction remain unset. Task failure or budget exhaustion with a valid score
still counts as completed execution; an execution error produces a nonzero exit.
Resume requires the same effective mode and output directory. Older snapshots
without the new field retain their `compare` behavior. Switching modes requires
a new output directory; results from separate runs are not automatically paired.
`--report` reads the recorded mode and cannot be combined with mode/output overrides.

### Paired comparison and reports

```bash
.venv/bin/python -m openrsi evaluate acceleration --config openrsi/config/experiments/acceleration_8methods.local.json --dry-run
.venv/bin/python -m openrsi evaluate acceleration --config openrsi/config/experiments/acceleration_8methods.local.json
.venv/bin/python -m openrsi evaluate acceleration --config openrsi/config/experiments/acceleration_8methods.local.json --resume
.venv/bin/python -m openrsi evaluate acceleration --report runs/acceleration-8methods-20261110-v3
```

Dry-run validates and displays the planned comparison without launching models
or simulators. Use resume to retain completed cases and continue interrupted
work according to the controller's recorded state. The report must distinguish
completed measurements from pending or failed cases. Resuming retains task
scores but disables speedup reporting because interrupted timing is not a
continuous paired measurement.

`version: 1` identifies the configuration schema. `cases` contains explicit
`task`, `seed`, and `layout` values. `max_steps` bounds simulator execution;
`case_timeout_seconds` and `startup_timeout_seconds` bound case execution and
service startup. The `machine` section selects interpreters, assets, model,
reasoning effort, ports, and native workflow budgets. `policy` selects the
shared `pi05_rlinf` model and its unchanged model settings. The controller
records the resolved configuration and requires an identical one for resume.

On a machine already running HarnessVLA, stop its existing batch controller
cleanly before starting a GPU comparison. Keep its batch configuration and result
directory intact for its own `launch-batch --resume` command. Do not terminate
processes by broad name matching or reuse its active result directory.

## Local validation (2026-11-10)

The targeted acceleration, service, native-method and launcher regression run
passed 108 tests using `.venvs/reference-policy/bin/python`. Ruff and shell syntax
checks passed. This does not claim the entire repository test suite passed: the
minimal controller environment lacks several optional dependencies, and the
existing UI changes have separate architecture-test failures.

A real saved `stack_bowls` observation was replayed through the pinned Kit server
and the existing 3.35B Pi0.5 checkpoint. Model loading took about 20.0 seconds;
four `[50,14]` action requests took 0.292, 0.115, 0.112 and 0.127 seconds including
RPC. Interleaved episodes with identical seeds produced bit-identical matching
action chunks, while each episode's second request advanced its RNG state.
These are integration checks, not an end-to-end speedup measurement. Evidence is
under `runs/acceleration-validation/inference-result.json`.

The native RoboDojo capture check produced 90 camera records with nonzero RGB
images under `runs/acceleration-validation/native-capture-4/camera/`. The earlier
startup attempts are retained for diagnosis and excluded from the fresh `-v3`
comparison. Original HarnessVLA results remain under
`runs/rpent-generalization-control`; its controller stopped with `interrupted`
status and no surviving owned processes.

## Failure analysis and repair validation (2026-11-11)

The initial `runs/acceleration-8methods-20261110-v3` comparison finished with
22 scored executions and 10 execution errors; none of the scored executions
achieved the task. Of the 22 task failures, 17 reached 200 control steps, four
EmbodiedEvo runs exhausted 20 decisions at 18 control steps, and one RoboProbe
run ended at 183 steps. These endpoints do not establish why the underlying
robot policy failed the task. Detailed case records and repair mappings are in
`runs/acceleration-validation/previous-run-failure-analysis.json`.

| Method | Execution errors | Cause | Repair |
| --- | ---: | --- | --- |
| RoboICL | 4 | The 20-decision limit raised an exception before final score/receipts were saved. IK guards shortened action chunks, so actual execution was 167–190 steps. | Finalize at the configured decision limit, score the actual environment state, and record `budget_exhausted`, actual steps and dialogue turns. No padded actions or fabricated success. |
| HexaShell | 4 | Both pinned robot geometry files were missing; import-only preflight missed the asset check. | Restore `X5A.urdf` and `robot_model.npz` using the checked-in manifest; verify size/SHA256 during preflight and native worker startup. |
| EMERGE | 2 | Layout 0 planner calls timed out at 360 seconds. One failed log also shows an unrelated remote plugin catalogue HTTP 503. | Disable unused plugin discovery for structured model calls; allow one 180-second attempt retry inside the same 360-second total deadline, retaining all attempt evidence. |

The exact remote cause of the EMERGE stalls is not proven. Both previously
failed inputs were replayed unchanged, including model, reasoning effort,
schema and 21 hash-verified images, and succeeded on the first attempt in
16.02 and 11.26 seconds. Evidence is in the `emerge-*-timeout-replay-20261111`
directories under `runs/acceleration-validation` (the baseline directory is
`emerge-timeout-replay-20261111`). Timeout retries do not replay robot actions;
failed-attempt token usage remains explicitly unknown and all wall time counts.

The retest configuration is
`openrsi/config/experiments/acceleration_8methods_retest.local.json`, targeting
`runs/acceleration-8methods-20261111-v4`. It preserves the original task,
layouts, seed, model, control/decision budgets and worker caps. Repairs apply
equally to both arms; the three repaired methods run first. Small repair smoke runs are separate from the 32-episode
comparison and must not be included in its speedup results. Reports now expose
executed step/LLM-call totals and warn about differing work between arms.
LLM-call counts denote logical service operations; individual transport attempts
and incomplete token accounting after timeouts are retained in `attempts.json`.

The repair regression suite passed 129 tests and six subtests in the selected
policy interpreter. The recorded summary, verified asset receipts and both
previous-input replays are in
`runs/acceleration-validation/repair-validation-20261111.json`. This is not a
claim that the entire repository test suite was run.
