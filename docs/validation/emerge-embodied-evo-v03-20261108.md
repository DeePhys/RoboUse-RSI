# EMERGE / EmbodiedEvo v0.3 capability validation

> Historical initial checkpoint. Subsequent native implementation, UI launches,
> reset support, perception, recovery, knowledge controls and training-data fixes
> are documented in [the capability follow-up](emerge-embodied-evo-v03-capabilities-20261108.md).
> The initial coverage table below is not the final acceptance status.

Base: `main` at `c5a0c84a05e576cf84e8ece51c1d9fa43ec840ab` (tree
`8c83cd4c27011eff24d8934720624afa15a18091`). Branch:
`user/fyhong/emerge-embodiedevo-v03`. No push or PR is part of this validation.
The v0.2 implementation was selectively ported by main; it is not cherry-picked
again. Changes are limited to attached-agent startup preview, the RoboDojo host's
camera startup settings, focused tests and this report. Method, CLI, UI, recorder,
shared contracts and benchmark source behavior are otherwise unchanged. No
preexisting learned task knowledge is supplied.

## Scope and evidence

CPU capability tests use deterministic model/policy/environment fixtures at
external boundaries and the actual service runtime, cell worker, recorder,
exporter and built-in UI. They prove interface behavior, not native robot motion,
model reasoning, grasp success or benchmark performance.

The built-in UI in this revision is an experiment observer. Experiments start
through the existing CLI; the UI displays their actual records. It does not
currently provide an experiment launch form. No UI change was made.

| Mechanism | Existing implementation / acceptance result | Remaining acceptance boundary |
| --- | --- | --- |
| EMERGE plan and verified progression | `PlanStack`, persisted `method-state/plan.json`, `VerifiedAgentWorkflow`; fixture verification/recovery tests pass | Original PLAN.md object/criterion protocol and matching UI plan view are not implemented |
| EMERGE local recovery | Generic stack push/pop preserves parent progress; failed verifier triggers bounded recovery in fixture | Native multi-step failure/replan demonstration remains required |
| EMERGE specialist delegation | Independent verifier role, structured verdict/reason; fixture and real Astra/native post-action calls recorded | No claim of nonblocking parallel specialists or native perception delegation |
| EMERGE pre/in/post checks | Post-action verifier exercised | Prerequisite and continuous in-action monitoring are not covered by this preset |
| EMERGE context maintenance | Existing full/anchored/recent memory interfaces | HISTORY.md/MEMORY.md compaction and episode fact replacement not validated |
| EMERGE imagination | Generic candidate scoring API has fixture tests | Cosmos future-frame scoring/execution selection not tested |
| EMERGE progressive tools / modes | Skill document loader and tool permission configuration exist | Original planning-to-operation permission transition not validated |
| EMERGE spatial perception | Optional perception service injection exists | SAM3/VGGT localization and downstream action provenance not validated |
| Evo persistent code and partial error | CPU regression and native RoboDojo: action then intentional error, namespace survives, next cell observes step 1 then executes step 2 | This probe exercises code/control feedback, not a successful manipulation |
| Evo Playground reset and budgets | Code/action limits exist; Test reset is forbidden | Same-scene reset raises `NotImplementedError`; reset/replenishment and cumulative wall budget acceptance not met |
| Evo executable Skills / Lessons | Actual Playground helper and evidence-limited lesson saved and frozen; independent Test loads/calls the executable helper | The helper is a bounded native interface probe, not a learned grasping skill |
| Evo frozen isolated Tests | Two CPU workers and two independent native simulator/agent/worker/workspace runs load the same unchanged snapshot; native marker-absence assertions and exact Skill-source checks pass; fixture writes/reset denied | Same layout used to test isolation, not a scene-diversity effect comparison |
| Evo cross-model transfer | Snapshot loading interface available | Three matched model-B groups not run |
| Evo cross-task transfer | Explicit external frozen knowledge path available | Same/related/mismatched/no-memory groups not run |
| Evo distilled vs full exploration | Raw records and frozen files retained separately | Matched success/token comparison not run |
| Evo partial skill after failed task | Fixture executes helper, fails whole task, freezes and calls helper in two fresh Tests | No native grasp/lift/transport claim |

Upstream revisions already recorded in `licenses/native-methods-integration.json`:
EMERGE `d6d0a2e2016ce363be8a9c5352c849a161291aef`, EmbodiedEvo
`689a09b419d2555bf94f7345f58c62969a43739e`. Main uses its shared cell kernel
instead of the excluded upstream EmbodiedEvo worker/snippets.

## Per-action trajectory requirement

Keep `recording.primary: both` and set an explicit `recording.dataset_root`
outside the source tree. Each executed **control step** must have observation
`t`, the actual native action `t`, and observation `t+1`, including every
configured camera. This is control-frequency recording, not model-call keyframes
or unobserved interpolation at the physics substep frequency.

Raw transitions/images remain in `episodes/` and `artifacts/`, including failed
episodes and actions completed before a code exception. Normal `robot` LeRobot v3
segments store observation-t videos, state, action, next state, task, control
index and timebase. Final next-observation images remain in raw evidence.
`robot_instruction` additionally needs a proven actual LLM-to-policy instruction
chain; direct Python actions must not be labelled as policy instruction data.
ShareGPT export records the actual public model request/answer, not hidden reasoning.

The exporter reopens the official LeRobot reader, checks every action value,
decodes every camera video and checks frame count and timestamps. Proven harness
safety holds can be excluded from training with explicit exclusion reasons;
their raw executed transitions remain. Do not silently drop failed task frames
or change this selection rule to inflate sample counts.

New regression `test_every_control_before_and_after_code_error_has_video_and_action`
executes two controls then raises, retains a Python variable, executes a third
control, and checks all three action/state rows and both camera products through
the actual recorder/exporter/UI. Training eligibility and task success remain
separate labels.

## Reproduce the CPU acceptance checks

Use Linux Python 3.12 in a dedicated venv. The tested CPU export stack uses
LeRobot 0.6.1, torch 2.11.0+cpu, torchvision 0.26.0+cpu, PyAV >=15,<16, NumPy
>=2,<2.3, huggingface-hub >=1.6,<2, packaging >=24.2,<26, and cmake
>=3.29.0.1,<4.2. PyAV 17.1/16.1 did not support the tested LeRobot API path;
the initial failures are retained. This CPU stack is separate from Isaac Sim's
Python 3.11 / NumPy 1.x environment. Do not install it into a shared simulator venv.

```bash
python -m pip check
python -m pytest -q tests/test_native_methods.py tests/test_planning.py \
  tests/test_campaign.py tests/test_live_ui.py tests/test_architecture.py
python -m pytest -q tests/test_team_method_acceptance.py \
  tests/test_native_methods_recording.py tests/test_instruction_datasets.py \
  tests/test_training_recording.py tests/test_dataset_collection.py
python -m pytest -q tests/test_ui_browser.py
python -m openrsi agent --config openrsi/config/emerge.example.json --dry-run
python -m openrsi agent --config openrsi/config/embodied_evo.example.json --dry-run
python -m openrsi ui /absolute/path/to/runs --port 19308
```

Use Playwright Chromium (or a private `chromium` executable on PATH) for browser
checks. A800 used a private headless-shell installation and extracted browser
libraries; no shared system packages or other experiments were changed.

Initial disjoint suites: 65 capability + 46 recording/export + 9 browser tests
passed. With three additional parameterized preview/trajectory cases, the final
affected method/data suite passed 79 tests. The remaining initial capability and
browser tests passed previously. Native adapter/host/architecture checks passed
30 tests after preparing the required pinned Git source metadata. Total distinct
targeted tests: **144**. Fork and websockets deprecation warnings were retained.
`pip check` passed after dependency constraint correction.

Evidence roots on A800:

* `/gaozt-test1/fyhong/openrsi_integration/worklogs/v03-20261108/`
* `/gaozt-test1/fyhong/openrsi_integration/runs/v03-20261108/exports-v3/`
* `/gaozt-test1/fyhong/openrsi_integration/runs/v03-20261108/trajectory-final/`

The EMERGE-policy and Evo-code UI screenshots are explicitly fixture evidence.
A800 GPUs were occupied; no GPU experiment was started there. H20 fallback
checkout is prepared, but RTX native validation uses the authorized 5090 host.

## Native benchmark scope

5090 workspace: `/home/ubuntu/fyhong/openrsi_v03_validation/`. Dedicated Python
3.11 overlay reuses existing Isaac Sim 5.1 packages without installing into the
shared environment. RoboDojo, IsaacLab and cuRobo files are checked against all
hashes in `benchmark-dependencies.json`; upstream sources remain unpatched.
The initially available assets did not include Generalization clutter objects.
The scene loader raised `TypeError` on missing object metadata before robot
actions. Native startup failures and dependency diagnostics are kept in
`worklogs/camera-preflight*.log`; they are infrastructure failures, not scored
task failures or training trajectories.

For `stack_bowls_random`, seed 2, layout 0, prepared and verified 218 selected
official asset files at dataset revision
`0a709fe7863f6c869a8d141676585a883fce4270`. Assets are in the independent
`data/robodojo` directory; the original shared asset tree was not modified.
The resulting full cluttered scene and all three RGB cameras ran on RTX 5090.

Two issues found by native startup were corrected:

* Generic `agent --dry-run` did not know the simulator-host-only
  `attached_benchmark`. A preview-only adapter now checks declared operations
  without starting a simulator or enabling standalone execution.
* The eval host omitted upstream `add_zero_delay_kit_args` before AppLauncher.
  It now applies upstream's synchronization settings at startup; native logs
  confirm `zero-delay Kit settings active; one delivered frame per capture`.
  This avoids treating a lagged camera frame as the current control observation.

The first Astra diagnostic proposed an incomplete single-arm command. The native
executor rejected it before physics (`KeyError: right_arm_joint_state`); there
were **zero actual controls**, three model records and no robot dataset. Its
records remain in `runs/emerge-native-01`; it is not a training trajectory or a
method success. The corrected experiment uses complete dual-arm native commands.

Synchronized native short runs use the local `gpt-6-astra` relay through a bounded
SSH file courier; credentials remain on the workstation. EMERGE executes one
small joint motion and receives a separate verifier's observed-motion verdict.
EmbodiedEvo executes a native step, deliberately raises, then retains its marker
and observes step 1 before executing a second step. The native Playground's
first attempted cell executed no actions; all three cell versions and feedback
are retained. Skills/Lessons are generated within this experiment, not imported.

The frozen knowledge SHA-256 is
`214c811efac5789dd98b7d078e4197f3636551835ab4a2d822f0b525c843f204`.
Independent Tests use new simulator processes, agents, Python workers and
workspaces on the same official layout to test isolation. This checks frozen
loading and execution; it is not a comparison across scene distributions.

The native trajectory auditor in `worklogs/audit_native_trajectories.py` compares
all raw executed transitions with every exported action row and decodes all
three camera videos. No direct Python/joint action is relabelled as an LLM
policy instruction. Native `robot_instruction` is therefore empty; causal
instruction export is covered by the deterministic policy-delegation tests.
Native VLA delegation, native recovery branches and the full effect comparison
remain unverified.

| Synchronized native run | Executed controls / LeRobot frames | Cameras per control | Actual model calls | Task success |
| --- | ---: | ---: | ---: | --- |
| EMERGE decision/action/verifier | 1 | 3 | 3 | false |
| Evo Playground, including error-before-continuation | 2 | 3 | 6 | false |
| Evo independent Test 1 | 1 | 3 | 3 | false |
| Evo independent Test 2 | 1 | 3 | 3 | false |

All five controls round-trip with matching action values and all 15 corresponding
camera frames at 25 Hz; next observations are also preserved in the raw records.
Native actions have 14 scalar command values. The Playground finishes because
its six-decision budget is reached after freezing; the final UI correctly shows
budget exhaustion and task failure. The Tests execute the exact frozen
`native_hold_step` function and assert that no Playground marker is present.
Their frozen snapshot file remains byte-identical. These holds demonstrate
execution/isolation, not grasping or stacking skills. Fifteen actual model calls
belong to the synchronized runs, plus three calls in the zero-control diagnostic.

Four native UI captures and browser receipts are in `worklogs/ui-native/`; all
four displayed actual run records and three camera views without page errors.
`worklogs/native-trajectory-audit.json` and `frozen-tests-receipt.json` are the
machine-readable final checks. Full logs, raw arrays/images, model exchange
evidence and LeRobot products are additionally backed up in
`references/native-validation-records.tar.gz`. No GPU experiment remains running.

Implementation commits before this report:
`a482b5c64e0492be2210ebb5f960b4cce2c1cb07` (preview/acceptance) and
`342469e6891d6b70a595a56a7366113abd542113` (camera startup synchronization).
Early synchronized runs used the latter camera patch on the former commit;
the preserved dirty flag and exact patch identify that source state. Later
checkout state was synchronized to the camera commit. No benchmark source patch
was applied.

Generalization evaluation targets the official 12 tasks: stack_bowls, push_T,
pack_objects_into_box, fold_clothes, hang_mugs, sweep_blocks,
pour_liquid_into_cup, make_toast, arrange_largest_number,
sort_nesting_dolls_by_size, store_laptop_and_headphones, stack_blocks.
Task variants/layout IDs must come from the pinned official asset manifest.
Do not substitute a seed for a layout ID or count an ordinary task as a
Generalization run. Five to ten scored runs per task follow capability checks;
this document does not claim those effectiveness runs are complete.

## PR draft

Title: Verify EMERGE and EmbodiedEvo v0.3 isolation and complete control recording

Fixes attached-agent startup previews and applies the upstream camera
synchronization hook before the RoboDojo eval host starts Kit. Adds scoped
regression coverage for persistent execution after partial errors,
an executable local helper transferred from a failed Playground to two isolated
Tests, and per-control camera/action export across a code failure. Documents
tested environment constraints and the remaining paper-specific/native
acceptance gaps. No shared contracts, method presets or UI behavior changed.

Validation: 144 distinct targeted tests, four native short runs on the official
Generalization layout, five recorded controls verified through LeRobot, frozen
skill execution in two fresh Tests, and four native UI screenshots. Task success
was not achieved; VLA delegation and full effect evaluation remain out of scope
for this capability pass.

## Usage on the prepared 5090 workspace

```bash
ssh 5090
cd /home/ubuntu/fyhong/openrsi_v03_validation/OpenRSI
BASE=/home/ubuntu/fyhong/openrsi_v03_validation

# Preview configuration and method bindings without a model or GPU run.
$BASE/environments/sim/bin/python -m openrsi agent \
  --config $BASE/worklogs/emerge-native.json --dry-run
$BASE/environments/sim/bin/python -m openrsi agent \
  --config $BASE/worklogs/embodied_evo-native.json --dry-run

# Inspect experiment records in the built-in UI.
$BASE/environments/datasets/bin/python -m openrsi ui $BASE/runs --port 19308

# Recheck every recorded native action and all camera videos.
PYTHONPATH=. $BASE/environments/datasets/bin/python \
  $BASE/worklogs/audit_native_trajectories.py
```

From the workstation, `ssh -L 19308:127.0.0.1:19308 5090` exposes the loopback UI
at `http://127.0.0.1:19308`. Logs and immutable exported datasets are separate:
`$BASE/runs/<run-group>/...` and `$BASE/runs/datasets-synchronized/`.
LeRobot paths and frame counts are listed in
`$BASE/worklogs/native-trajectory-audit.json`. Load a listed segment with:

```python
from lerobot.datasets.lerobot_dataset import LeRobotDataset
dataset = LeRobotDataset("openrsi/native", root="/absolute/path/to/segment_000",
                        video_backend="pyav")
sample = dataset[0]  # action + state + timestamp + all camera tensors
```

To run another bounded probe, start the workstation courier with a finite request
limit, then use `$BASE/worklogs/launch_native.py <method> <new-run-group>` on 5090.
The launcher accepts `emerge`, `embodied_evo`, `embodied_evo_test1` or
`embodied_evo_test2`, reads their matching `worklogs/*-native.json`, sets the
separate dataset interpreter and a 900-second process limit. Choose fresh
Playground knowledge/frozen paths for a new experiment; do not overwrite the
recorded frozen snapshot. Keep the shared local Astra relay running; the courier
does not own that service. Portable examples remain in
`openrsi/config/emerge.example.json` and `embodied_evo.example.json`; the native
JSON files in worklogs record the exact host-specific settings used here.
