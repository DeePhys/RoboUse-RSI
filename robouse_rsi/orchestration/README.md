# Workflows and agent coordination

The workflow determines when to make decisions, invoke tools, validate, retry, or terminate based on the current state. The Runner provides callable operations and returns results, while components implement algorithms, services, and adapters handle external interactions. Orchestrations can be managed by the same Agent in a continuous decision-making process, or tasks can be assigned among multiple roles.

| Requirements | Entrypoint | Behavior |
| --- | --- | --- |
| Single-Agent Decision Making and Tool Calls | [Agent Workflow](workflows/agent.py) · [AgentRunner](../runtime/runners/agent.py) | Assemble decision input, process `call`, `result`, or `finish`, and record receipts and budget |
| Validation Plan and Recovery | [Validation Workflow](workflows/verified_agent.py) · [EMERGE-Policy](../methods/emerge_policy/README.md) | Validator output evaluation, workflow decides to proceed, retry, or switch branches |
| Direct actions or persistent code sessions | [Action chunks](workflows/action_chunks.py) · [Code sessions](workflows/robot_cells.py) | Initiate the next decision based on feedback from each executed segment |
| Strategy Supervision and Takeover | [Window Monitoring](workflows/window_supervision.py) · [Monitoring Protocol](supervision/README.md) | Screen, confirm, intervene, and recheck the strategy window |
| Multiple exploration, freezing, and independent testing | [Explore](workflows/exploration.py) · [Campaign](workflows/campaign.py) | Schedule trials and experience releases in the same scenario, then switch to a new test session |

## Code entry points

- [workflows/](workflows/) Define the decision order and branching within an episode. [campaign/](campaign/) Manage exploration across episodes and independent testing.
- [agents/](agents/) Implement agent decision-making, [planning/](planning/) save plans and branch states, [recovery/planning/](recovery/planning/) define intervention decisions and repair plan validation. Actual repair actions are in [execution/recovery/](../execution/recovery/).
- [assembling](assembly/) binds workflows, agents, tools, and contexts according to configuration. [Sub-agent delegation](assembly/delegation.py) creates independent Runners for each call, limits available tools and delegation depth, and associates sub-trajectories with the parent call. [Experiment entry](../runtime/launch/agent.py) initializes services, resets the environment, and completes recording. [Runner](../runtime/runners/agent.py) provides decision-making and execution interfaces to the workflow.

## Decisions and permissions

The `decide` method of a general agent returns three types of results. `call` proposes to invoke one or more tools, which the Runner validates for permissions and budget, and returns the actual execution result. `result` submits a structured judgment for further processing by the upper-level flow. `finish` terminates the current delegation. Tool permissions are determined by the agent's `allowed_tools` and the actual capabilities registered by the executor. [Decision Type](../core/decisions.py) · [Tool Registration and Invocation](../execution/tools/README.md)

Window supervision in RoboDojo can process screening results from previous windows when a new window is executed; supervision entry points for RoboCasa and RoboTwin use their respective drivers. When adjusting supervision, first verify the running protocol and the observation window assignment. [RoboDojo Native Supervision](supervision/NATIVE.md) · [Supervision Conditions](supervision/EXPERIMENTS.md)

## Extend a workflow

Inherit configuration from the closest reference method. In the general configuration, use the `workflow` property of named components to select the workflow and parameters. Custom factories return objects with a `context_kind` and a `run(context)` method; the registry accepts built-in names, `package.module:factory`, or the `robouse_rsi.methods` plugin. During assembly, the process checks whether the workflow matches the context type of the Runner. [Registry implementation](registry.py) · [Public context protocol](../core/workflows.py)

When creating a new branch, determine the next step in the workflow by calling the context-aware component. Modify the corresponding component and adapter when expanding tool permissions, adding physical actions, or integrating new model services. Validate and intervene share execution evidence, but task success should be judged by the native environment score. [Tool Interface](../execution/tools/README.md) · [Method Guide](../methods/README.md) · [Cross-episode Experiment](../../docs/experiments/research-workflows.md)
