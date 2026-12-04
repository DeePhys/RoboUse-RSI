# Spotter

**Paper:** [arXiv:2609.36808](https://arxiv.org/abs/2609.36808) · **Original Code:** [zqc3117/Spotter](https://github.com/zqc3117/Spotter) · **License and Adaptation:** [Source Information](#upstream-source-and-implementation-scope)

Method ID: `spotter`. Configuration entry: [settings.yaml](settings.yaml); Deployment configuration: [runtime.yaml](runtime.yaml).

Spotter screens for risk while the policy executes. When the expert model confirms an intervention, the runner performs the repair, returns control to the policy, and reviews the next window. This page covers RoboDojo. For RoboCasa and RoboTwin, see [paired supervision experiments](../../orchestration/supervision/README.md).

## Set up and run

Prepare RoboDojo simulation, the matched policy service, and the screen/judge model service. Configure service connections in [runtime.yaml](runtime.yaml), set tasks in settings.yaml, and define intervention budget in components.yaml.

```bash
python -m robouse_rsi methods run spotter --dry-run
python -m robouse_rsi methods run spotter
python -m robouse_rsi ui
```

Preview checks only the configuration. For the complete command of the underlying host and policy service, see [RoboDojo Supervised Deployment](../../orchestration/supervision/NATIVE.md).

## Configuration files

[settings.yaml](settings.yaml) defines the workflow and role bindings, [components.yaml](components.yaml) defines algorithm components, [runtime.yaml](runtime.yaml) configures services and resources. Settings are located in `components.<name>`, and `roles` bind five functional responsibilities; public interfaces are loaded via `defaults`. The complete structure is detailed in the [Configuration Guide](../README.md).

Components of this method: `loop`, `executor`, `reviewers`, `review_history`, `intervention_rules`. Shared responsibilities do not trigger additional calls.

| Field | Function |
| --- | --- |
| `components.loop.workflow.screening` / `screen_every` | Are screening performed, and at what frequency? |
| `components.loop.workflow.verify_repairs` | Has the fix been validated? |
| `components.executor.execution.supervision.bounded` | true - allows asynchronous screening to overlap with the next window; false - synchronously waits for the current screening |
| `components.intervention_rules.verification.supervision.confirm_windows/max_interventions` | Upgrade Confirmation and Intervention Budget |
| `bindings.screen` / `bindings.judge` | Lightweight screening device and expert model |

## Implementation and extensions

The public workflow is located in `orchestration/workflows/window_supervision.py`, and it executes in parallel with thread management in the [Window Supervision Runner](../../runtime/runners/window_supervision.py). The methods do not copy this loop.

| File | Modify the content |
| --- | --- |
| `settings.yaml` | Screening, validation of fixes, workflow selection |
| `components.yaml → components.executor.execution.supervision` | Window length, bounded parallelism |
| `components.yaml → components.review_history.verification.supervision.history` | Telemetry and History Review Scope Preservation |
| `components.yaml → components.intervention_rules.verification.supervision` | Risk threshold, confirmation count, trigger rule factory |
| `components.yaml → components.intervention_rules.verification.supervision` | Intervention budget, Recovery Strategy Factory |
| `components.yaml`'s `components.reviewers.verification.supervision.prompt_files` is equivalent to the `prompts/` directory. | Role instructions for common, screen, judge, repair, and verification |

`judge.md` describes the logic for continuing, repairing, and terminating; `repair.md` explains how to repair. After repair, observed validation does not load the repair instruction, and the contract also prohibits immediate repair from being re-applied. The original configuration that places repair instructions in the judge still loads.

Customize judgment rules to implement `factory(threshold, confirmations, **settings)` which returns a boolean value from the object's `update(verdict)` method; in `components.yaml → components.intervention_rules.verification.supervision`, the `criteria.factory` points to it. Implement custom recovery strategies with `factory(review, verification, **settings)` which returns an existing `InterventionStrategy` interface; the `intervene(request)` method is available. Extend the public `PlanReviewStrategy` to adjust judgment or plan criteria; in `components.yaml → components.intervention_rules.verification.supervision`, the `recovery.factory` points to it.

Rules do not hold robots or executors. The runner is responsible for executing repairs, recording the actual plan adopted, clearing old predictions from the strategy, and returning control. The current window interface supports continue, stop, and bounded repair_plan; unsupported replan or out-of-bounds actions will result in an error. Adding new repair action types requires corresponding executor adapters, and cannot be done solely by modifying the prompt.

## Inspect results

View the strategy window through stage events, then locate the screening, expert confirmation, takeover, repair, return, and reconciliation records. Async results are preserved in the reviewed window; when the result is received, the robot may have already entered the next window, and the result return time cannot be used as the observation time.

To inspect a repair, select the first policy window after the intervention and compare the before-and-after observations. This window is for verification only. If the episode ends before another window runs, verification is marked unavailable. Count takeover events for the intervention rate and use native scores for task success.

## Prompts and history

`prompts/common.md` is for common instructions; `screen.md` defines initial screening, `judge.md` defines continuation/repair/termination judgments, `repair.md` describes repair actions, and `verification.md` defines judgments on observations after repair. These are selected via `components.reviewers.verification.supervision.prompt_files`.

`review_history` configures the telemetry window and recent review history, preserving the complete original record. The `screen` can use a lightweight local VLM or bind to other generation services; the lightness and latency benefits depend on the actual model and measurements.

[Supervision Experiment Configuration](../../orchestration/supervision/EXPERIMENTS.md) · [Source and License](../../../THIRD_PARTY_NOTICES.md#spotter)

## Upstream source and implementation scope

| Project | Explanation |
| --- | --- |
| Reference version | [`e90090cbbd62`](https://github.com/zqc3117/Spotter/tree/e90090cbbd625d27f140b771cf72dfe0110b4a9d) |
| RoboUse-RSI Implementation | Integrate and adapt the screening, expert confirmation, supervision memory, and recovery workflow; by default, RoboDojo uses a shared strategy and control interface, which is not equivalent to the original RoboCasa configuration. |
| License | [MIT](../../../licenses/Spotter-MIT.txt) · [Adaptation notes](../../../THIRD_PARTY_NOTICES.md#spotter) · [Third-party notices](../../../THIRD_PARTY_NOTICES.md#spotter). RPent-derived components retain their [Apache-2.0 license](../../../LICENSE). |

When reporting results, please cite Spotter and record the supervised model, demonstration library version, window length, and intervention budget.

When enabling one-shot recheck, the `components.yaml` configuration `review_history.verification.supervision.example_loader` points to [example selection implementation](examples.py). This implementation prioritizes task matching, then falls back to task groups and policy families in order, alternating between selected repair and success examples. The custom loading function receives `bank, *, family, task, count` and returns a sorted list of example entries with image attachments.
