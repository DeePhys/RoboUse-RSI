# Recovery decisions and plan validation

intervention receives detection events and decides how to respond; actual actions, policy calls, budget, environment lock, and memory write are handled by the execution context.

```text
Observation / execution feedback → detection → MonitorResult
                                 ↓
                       InterventionRequest
                                 ↓
                  strategy → InterventionDecision
                                 ↓
               execution context: act / replan / stop
                                 ↓
                      receipts and events → memory
```

| File | Responsibilities |
| --- | --- |
| `pipeline.py` | The policy processes events sequentially, returning a replacement action, a re-planning request, a stop command, or a clear indication to continue. Unprocessed events default to stopping, which can be configured to throw an exception. |
| `window_review.py` | bounded repair plan schema, validation, and `PlanReviewStrategy`. The reviewer is injected externally and can use any compatible model service. |
| `*_rules.py` | Plan validation and optional experience rules corresponding to control capabilities; do not invoke simulator. |

The `EpisodeRunner` converts intervention decisions into zero-step interactions, enabling the generated ICL context to be read for reasons.
Continuously executing replanning is limited by `max_replans` to prevent infinite detection-replanning loops.

The default `generic` configuration allows direct grasping, immediate policy invocation, continuous policy calls, and does not automatically rewrite the plan.
Controller faults, motion amplitude, and execution budget checks are still retained. Explicit selection is available:

- `ROBOUSE_RSI_INTERVENTION_PROFILE=policy_recovery`: Require repair before returning policy, attempt policy first, then manually close, and lift after closure.
- `ROBOUSE_RSI_INTERVENTION_PROFILE=automatic_recovery`: Enables RoboTwin's built-in automatic rewriting and repetition failure plan limits; the `plan_revision` in the results saves the original plan, the revised plan, and the rationale.
- `ROBOUSE_RSI_INTERVENTION_CONFIG=/path/intervention.yaml`: Use a separate YAML/JSON configuration file to define rules, taking precedence over the profile. See `config/orchestration/intervention.py` for field details.

These configurations are loaded during runner initialization; they should be set before starting the experiment and recorded with the used profile.

Window supervision has been intervened by PlanReviewStrategy but its repair capability is still limited to nudge/rotate/gripper;
Other primitives and policy calls are defined in the `execution/tools` directory and executed by the recovery executor.
The `orchestration/workflows/episode.py` file determines the timing of execution, while `window_supervision.py` governs the intervention timing. The intervention components provide response decisions, manage execution contexts, and allocate budgets. Actions in window supervision are not applied to all agents.

## Apply an intervention in a workflow

In the `EpisodeWorkflow`, interventions before execution can replace actions, request re-planning, or terminate the episode; interventions after execution can terminate or execute and record recovery actions. The number of re-planning attempts and the execution of actions are determined by the execution context, and the intervention component does not autonomously advance the simulation.

In `WindowSupervisionWorkflow`, the workflow schedules both escalation to an expert and verification after a repair. Extend this component to change how recovery plans are generated. To change when they run or what happens next, extend the [method workflow](../../../methods/README.md). Each execution context defines which responses it supports.
