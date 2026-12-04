# Native benchmark adapters

This module integrates the native environments of RoboCasa, RoboDojo, RoboTwin, LIBERO, and LIBERO-PRO into RoboUse-RSI, providing observation, physical control, and native evaluation results.

| Position | Responsibilities |
| --- | --- |
| [config/integrations/benchmarks.py](../../config/integrations/benchmarks.py) | Each benchmark's factory, codec, dependency path, and optional tools |
| `loading.py` | Create a native environment, select an adapter; third-party dependencies deferred loading |
| `robodojo/` | Native environment factory, step-by-step execution interface, material and resource validation, and RoboDojo-specific motion adaptation |
| `service.py` | Expose BenchmarkSession as a service adapter with an operation whitelist |
| `references/robodojo/` | RoboDojo demonstration source reading, validation, and input conversion; not selecting online history |
| `protocol.py` | `BenchmarkSession` implements the core environment protocol, unifying lifecycle management, thread constraints, and explicit native observation access. |
| `codecs/` | Support reset, observe, execute, termination conditions, and result adaptation across various environments; output common Observation/ExecutionReceipt/EpisodeResult |
| `observations/` | Native image, state, depth, pixel inverse projection; privileged object information for evaluation and recording purposes |
| `control/` | Convert joint and end-effector actions and handle IK, servo, gripper, and base control. Recovery planning and policy resumption belong to the workflow. |
| `state/` | Capture and restore the physical state and native evaluation count, avoiding restoring the physical scene while retaining future scores |
| `rendering/`, `camera_*.py` | Rendering, calibration, black frame detection, and rendering context repair |
| `dependencies.py`, `sim_imports/` | Native dependency location, integrity verification, and third-party import compatibility |

## Session lifecycle

```text
Runtime / Services → BenchmarkSession → benchmark codec → native simulator
                       reset / observe / execute / is_done / result / close
```

Each benchmark is provided with `core.ports.EnvironmentCodec` for reset, observe, execute, episode_done, result, and action_schema. The `setup_demo` in RoboTwin, the observation cache in RoboCasa, and the real step count in RoboDojo are implemented within their respective codecs. Additional primitives can be specified in the benchmark declaration using the `tools` class, which receives `(environment, codec)` and declares available operations and read-only operations in accordance with `BenchmarkTools`, implementing `call` and the episode cache's `reset`.

Ordinary environment operations and benchmark extension tools run in the thread that creates a Session. The camera, motion primitives, and trajectory reading for LIBERO-PRO access the environment through the same session. When resetting a round, the historical camera cache is cleared, and after closing the session, all operations will be rejected.

## Benchmark controls and method-specific rules

```text
Orchestration recovery components
  ├─ Intervention: method-specific plan checks and corrections
  ├─ Benchmark Control: IK, servo control, gripper commands
  ├─ Benchmark Observations: images, state, back-projection
  └─ Benchmark State: physical state and native evaluation state
```

- `execution/recovery/{robocasa,robodojo,robotwin}.py` combines control and method rules to manage plan execution, budget, policy rollback, and recovery. Native control uses host-provided execution hooks for step-by-step execution and feedback recording, without independently deciding on experimental budget.
- `orchestration/recovery/planning/*_rules.py` retains existing planning rules, such as additional lift, correction for repeated failed plans, and restrictions on policy reversion. These are behaviors of the recovery methods and are not inherent rules of the benchmark; they are not loaded when directly `load_benchmark`.
- `execution/recovery/robodojo_supervision.py` is a trajectory-supervised execution bridge that repairs actions using real-world step counts and an independent repair upper limit.
- `state/` does not invoke the model or reset policy. Runtime restores its execution ledger after recovering the physical state and handles policy cache.

When comparing benchmarks, record the control capability, control step definition, and recovery budget for each environment separately. When analyzing existing results, use the corresponding step protocol of the experiment.

## RoboDojo integration

`robodojo/factory.py` uses the official environment factory to construct and then restore temporary client bindings and working directories. `control/robodojo_execution.py` performs IK continuity checks before an action is added to the native queue, updating the count upon successful enqueue. `observations/robodojo_capture.py` calls native observations and checks images according to configuration. These components do not modify third-party source code or global environment classes.

Native interpolation, IK solution, task physics, and scoring are still provided by RoboDojo. `evaluation/runners/robodojo.py` binds the RoboUse-RSI rollout to the current environment and is responsible for saving evidence and marking scoring interruptions after policy failures. Default behavior is to abort on failure; only explicitly configured cases allow interruption of scoring for healthy current states. The simulation runs in an independent process, and the resource root directory must be configured before importing the task module.

Fixed version of RoboDojo / IsaacLab source code remains unchanged; Python 3.11 / Sim 5.1 environment is checked before startup. Sim 6 is not supported and no longer compatible via source patch. See [Environment Instructions](../../../environment/README.md) for installation and dependency versions.

## Related modules

| Functionality | Position |
| --- | --- |
| RoboTwin → Pi0.5 Request Format | `integrations/models/robotwin_observation.py` |
| Image array layout conversion and RoboDojo frame decoding | [Image arrays](../../utils/image/arrays.py), [RoboDojo decoder](robodojo/image_decoding.py) |
| WXYZ Quaternion Calculations and Control Abnormalities | [WXYZ quaternion operations](../../robotics/representations/quaternions.py), `core/errors.py` |
| Control and Recovery Parameters | `config/execution/control/` |
| Experiment data and result paths | `config/paths.py` |
| RoboDojo Process Import, Kit Parameter Isolation | `runtime/hosts/robodojo_imports.py`, `runtime/hosts/kit_args.py` |
| Camera Diagnostics Workflow and Outputs | `runtime/validation/camera.py` |

Regression testing uses controlled native interface stubs to verify lifecycle, budget, plan corrections, and state recovery; real IK, physical snapshots, and task outcomes still require simulation validation.

## LIBERO-PRO

`load_benchmark("libero_pro", settings={"suite": "libero_object_swap", "task": 2, "seed": 0})` uses a fixed version of RLinf's LIBERO-PRO benchmark in a Python 3.11 environment. The `libero.py` module manages the benchmark's lifecycle; codec outputs unified observations and scores. The `control/libero*` directory provides OSC primitives, common cameras, and calibration inverse projection. Image directions are processed separately, and the native `terminated` flag indicates success.

Installation, configuration, and control protocol see [LIBERO-PRO Guide](../../../docs/experiments/libero-pro.md).

## Standard LIBERO

`name: libero`, using `libero_standard.py`, provides suite/task/seed, 7D OSC, overview/wrist views and native success criteria, with unified recording via the step reuse recorder and LeRobot export. `LIBERO_ROOT` points to an external installation, where models, assets, and dependencies are not packaged. It is registered separately from the existing libero_pro. For usage, see [EMERGE-Policy](../../methods/emerge_policy/README.md) and [EmbodiedEVO](../../methods/embodied_evo/README.md).
