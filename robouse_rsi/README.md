# RoboUse-RSI architecture

A method is implemented by a workflow, runner, and components. The workflow determines when decisions, validations, recoveries, or terminations occur. The runner dispatches calls according to the execution protocol, while components perform specific computations and connect to the model, strategy, or robot environment via services and adapters.

```text
Workflow ↔ Runner ↔ Components ↔ Services and Adapters
```

| Layer | Interfaces and Responsibilities | Code entry points |
| --- | --- | --- |
| Workflow | `run(context)` determines the order of operations, branches, and stage transitions. | [Workflows and Orchestration](orchestration/README.md) |
| Runner | Provide runtime context for workflows, prepare input data, constrain call budget, handle cancellation, process execution receipts, and manage run records | [AgentRunner](runtime/runners/agent.py) · [Execution System](execution/README.md) |
| Components | Assemble context, make decisions, execute actions, verify results, and extract knowledge | [Methods and Extension Interfaces](methods/README.md) |
| Services and Adapters | Manage service connections and resource lifecycles, converting component requests into protocols for models, policies, and environments | [Runtime services](runtime/README.md) · [External integrations](integrations/README.md) |

**At startup**, the framework reads the workflow and role bindings from `settings.yaml`, assembles the components declared in `components.yaml`, and loads the selected runner’s `runtime.yaml` to prepare its environment. **During execution**, the workflow advances based on component results. Individual components initiate model and environment I/O; the runtime manages resources, cleanup, and recording. [Method launcher](runtime/launch/method.py) · [Record format](runtime/RECORDING.md)

## Component responsibilities

| The researcher needs to modify what? | Modify position | Boundary |
| --- | --- | --- |
| Decision loop, plan recovery, supervision takeover, exploration, and testing | [Orchestration](orchestration/README.md) | The validation component makes a decision, and the workflow determines the next step. |
| This round's visible history, demonstration, and knowledge | [Context](context/README.md) | Historical selection and context assembly preserve the original records. |
| Action blocks, code sessions, Skill, or policy calls | [Execution](execution/README.md) | Execution receipts record actual actions and errors, with task success judged by benchmark score |
| Risk detection, target verification, and reference metrics | [Evaluation](evaluation/README.md) | Separate online decisions from offline experiment statistics |
| Extract, refine, and update knowledge from experience | [Learning](learning/README.md) | Learning: Acquire and refine new knowledge, Context: Manage the storage, dissemination, and retrieval of knowledge |

Components can be implemented by programs or models, and a single instance can fulfill multiple roles. For example, in RoboICL, the `policy` simultaneously binds `orchestration` and `execution`, generating control actions with a single model call, while the `history` independently selects historical data. General agents, action dialogues, code conversations, and parallel supervision each have their own execution protocols. The inputs, return values, and resource ownership of components must align with the selected protocol. [RoboICL Configuration](methods/robo_icl/settings.yaml) · [Working Context](context/assembly/README.md)

## Where to implement a new capability

Methods-specific algorithms and prompts are placed in `methods/<name>/`, with reusable algorithms grouped under corresponding sub-systems. Robot geometry, perception, and motion control belong to `robotics/`. Protocol conversion for external models or benchmarks is handled in `integrations/`. The UI reads events, attachments, and results from experiment logs and supports independent replay. [Method Development](methods/README.md) · [Robot Capabilities](robotics/README.md) · [Trajectory Viewer](ui/README.md) · [Architecture Constraint Testing](../tests/test_architecture.py)
