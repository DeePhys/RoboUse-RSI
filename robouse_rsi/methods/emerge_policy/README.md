# EMERGE-Policy

**Paper:** [arXiv:2608.29896](https://arxiv.org/abs/2608.29896) · **Original Code:** [EMERGE-Policy/EMERGE-Policy](https://github.com/EMERGE-Policy/EMERGE-Policy) · **License and Adaptation:** [Source Information](#upstream-source-and-implementation-scope)

Method ID: `emerge_policy`. Configuration entry: [settings.yaml](settings.yaml); Algorithm component: [components.yaml](components.yaml); Deployment configuration: [runtime.yaml](runtime.yaml).

The main agent maintains and restores branches, independently verifying the evidence of role execution before, during, and after execution. Default configuration enables historical integration and progressive monitoring; perception delegation requires explicit configuration.

## Set up and run

Default configuration uses LIBERO spatial task 0 and a structured model service. First, install the simulation and assets according to [environment guide](../../../environment/README.md), then configure the operator/verifier services in [runtime.yaml](runtime.yaml). The two services can share the same model service, but are invoked separately and recorded.

```bash
python -m robouse_rsi methods run emerge_policy --dry-run
python -m robouse_rsi methods run emerge_policy
python -m robouse_rsi ui
```

RoboDojo requires corresponding arm action or policy delegation interfaces. See the VLA delegation example in [emerge_policy_robodojo.yaml](../../recipes/experiments/emerge_policy_robodojo.yaml); this workflow differs from the default complete plan control configuration.

## Configuration reference

[settings.yaml](settings.yaml) Select the shared `AgentWorkflow`, enable plan control via `workflow.control`. Execution loops, state storage, and role calls are provided by the shared library.

| File | Modify the content |
| --- | --- |
| `settings.yaml → components.loop.workflow.control.plan/recovery` | Planning horizon, tool documentation reading requirements, recovery strategy, number of recovery attempts, and depth |
| `components.yaml → components.plan_verifier.workflow.control.checks` | Validation of roles, pre-execution checks, monitoring during execution, and frequency |
| `components.yaml → components.history_archive.workflow.control.context` | History integration threshold and number of items to retain; other methods can skip loading it |
| `prompts/controller.md` | Guidelines for the Main Agent's Behavior |
| `prompts/verification.md` | Independent validation criteria for role judgments |
| `prompts/perception.md` | Optional perception roles prompt |
| `components.controller.agent.allowed_tools` / `execution` / public actions presets | Action Contract, Allowed Tools, and Execution Budget |
| `runtime.yaml` | Model service connection and role binding; model name and environment task in settings.yaml |

The tool name mapping in `settings.yaml` retains `emerge.plan/tool/mode`, compatible with existing control prompts. Other methods default to `plan.create/tool/mode`. The `workflow.py` module only supports the old `method: emerge` deployment entry and does not include a second algorithm.

## Shared components

- `orchestration/workflows/agent.py`: Shared Agent loop, optional planning control.
- `orchestration/planning/control.py`: Timing, recovery, and re-planning checks.
- `orchestration/planning/verified_plan.py`: plan execution, stack recovery, fact and evidence constraints.
- `orchestration/agents/planned.py`: Extend planned context to include selected agent and conversation.
- `evaluation/verification/plan.py`: Independent validation role.
- `execution/tools/guards.py`: Tools call guard checks.
- `runtime/recording/plan.py`: State and evidence files.

Post-execution validation is always enabled, and all subgoals must have evidence of success for the corresponding main goal. The `before_action` and `during_execution` parameters can be individually configured; for failed attempts, the `strategy` can be set to `branch` (pushing to a recovery branch) or `retry` (retaining the original goal for re-attempt). After reaching the `replan_after` threshold, the system returns to planning mode.

Optional perception delegation in `control.perception` can set `role`, `instructions_file`, and an optional `geometry_tool`, reusing the segmentation and read-only geometry tools from the execution configuration. It does not reimplement segmentation or geometry algorithms.

## Extend the shared workflow

Custom methods can be configured to share workflow capabilities without importing the EMERGE Python module. Predefined settings for named methods only express their own schemes; combined experiments should be established as separate methods or experiment configurations.

`components.history_archive.workflow.control.context` is an optional history processing component and is not a prerequisite for enabling a workflow. Persistent sessions are maintained by the provider and cannot be simultaneously enabled with history capture. Tasks and global experience libraries remain independent and are configured via `components.history.memory.experience`.

Each step within a remote primitive is not executed locally, so it cannot be monitored step-by-step. The default value of `checks.unmonitored_tools` is `reject`; when explicitly set to `boundary`, these primitives are only checked before and after the call, and actions performed by the local executor on VLA still undergo step-by-step monitoring.

## Inspect the plan and results

Model establishment plan: Action permissions are granted only after reading the tool documentation and selecting an execution mode. Progress toward subgoals requires evidence of completion for the same activity goal; the recovery branch must be successfully completed before returning to the parent goal, which still requires independent validation. `unknown` is not considered as passed.

State and evidence are stored in the `method-state/emerge/` of an episode, allowing for verification of plans, validation of conclusions, and stack recovery per episode. Validation is performed by the model, with overall success judged by benchmark score. Independent expert calls are wait-based; current history processing is handled by the program, without establishing an additional memory model.

After enabling the perception role, RoboDojo uses segmentation and RGB-D inverse projection to measure geometric positions. When comparing with the original paper, please note the perception method used here. The VGGT and Cosmos/Robometer candidate scoring chains must be separately integrated.

## Customize the prompts

The prompt entry point for the main Agent is `components.yaml → components.controller.agent.instructions_file`; the verification prompt is located at `components.yaml → components.plan_verifier.workflow.control.checks.instructions_file`. The file `prompts/perception.md` serves as an example for optional perception roles, and no role is bound by default. When enabled, it requires configuration of the role service and `control.perception`, and editing the documentation alone does not activate additional Agents.

## Upstream source and implementation scope

| Project | Explanation |
| --- | --- |
| Reference version | [`d6d0a2e2016ce`](https://github.com/EMERGE-Policy/EMERGE-Policy/tree/d6d0a2e2016ce363be8a9c5352c849a161291aef) |
| RoboUse-RSI Implementation | Adapt knowledge documentation, plan coordination, validation, and general prompts; organize recovery and optional perception delegation through public components, excluding the complete candidate scoring chain of Cosmos/Robometer |
| License | The upstream [Apache-2.0 text from `docs/LICENSE`](../../../LICENSE) is retained. Package metadata at the same revision declares MIT. See the [third-party notices](../../../THIRD_PARTY_NOTICES.md#emerge-policy) for the discrepancy and adaptation details. |

When citing EMERGE-Policy, please indicate the perception model, validation role, and recovery strategy used. Differences between the upstream license file and the software package metadata are described in the table above.
