# Run, configure, and extend methods

Reference methods can be previewed using `python -m robouse_rsi methods run <method_name> --dry-run`. To compare a parameter, inherit the reference configuration. For long-term maintenance of your implementation, copy the method into the editable source code.

Keep reusable method implementations and their defaults in `methods/`. Save experiment-specific tasks, checkpoints, seeds, and budgets in [recipes/](../recipes/README.md). For variants using the method schema, use `extends` to inherit the method's `settings.yaml` and override only the experimental differences.

```bash
python -m robouse_rsi methods list
python -m robouse_rsi methods create my_method --from robo_icl
python -m robouse_rsi methods run my_method --dry-run
```

Copy and modify the file in `robouse_rsi/methods/my_method/`. Use lowercase `snake_case` for the directory and method ID, while preserving the original spelling for the display name.

| File | Modification Timing |
| --- | --- |
| [settings.yaml](spotter/settings.yaml) | Method entry point. Set the display title and description under `method`, specify the task and workflow, choose a Runner, and bind responsibilities to named components. |
| [components.yaml](spotter/components.yaml) | Define the specific implementations, prompts, and algorithm parameters for Agent, Context, Execution, Evaluation, and Learning. |
| [runtime.yaml](spotter/runtime.yaml) | Configure the execution backend, services, connections, and resources |
| `prompts/*.md` | Modify the expression or output requirements for role instructions and visible information. |
| `prompts/render.py` (as needed) | In RoboICL and RoboProbe, combine templates with the current task, action specification, or historical format to form model input |
| Optional Python files | Connect to factory to access custom history selection, strategies, workflows, or assembly logic |

PyRUA-Lean, HexaShell, and EmbodiedEVO invoke execution or learning components from the library through configuration. Other methods also offer local extensions, such as [historical selection in RoboICL](robo_icl/memory.py), [supervised demonstration selection in Spotter](spotter/examples.py), and [exploration configuration in HarnessVLA](harness_vla/campaign.py). New methods can be derived from the closest existing approach by only editing the corresponding entry point.

## Change one experimental variable

For example, RoboICL defaults to using an expert trajectory. Save the following content as `zero_shot.yaml` to reuse the model, history selection, task, and action block lengths, only disabling demonstration.

```yaml
schema_version: 3
extends: robouse_rsi/methods/robo_icl/settings.yaml
components:
  policy:
    execution:
      shots: 0
```

```bash
python -m robouse_rsi methods run --config zero_shot.yaml --dry-run
```

Compare the `shots`, `memory_capacity`, and `action_horizon` values between the two previews. Before running, prepare the model, benchmark assets, and expert trajectories under one-shot conditions. Verify that the demonstration indeed enters the requested scenario, and check the model inputs saved during execution. [RoboICL Setup](robo_icl/settings.yaml) · [Trajectory Viewer](../ui/README.md)

## Configuration rules

- `extends`: inheritance experiment, `defaults`: load public fragments sequentially, with the current file overriding the last one. Mapping recursive merge, list global replacement. Omitted fields inherit original values, `null` deletes inherited items, `false` explicitly disables the switch.
- `components_file: components.yaml` introduces the component definitions for this method. Workflow-specific components are declared in `settings.yaml`, and component names in both files must be unique.
- `components` define named implementations, and `roles` bind responsibilities to components. A component may fulfill multiple roles, and the workflow determines the call sequence and frequency. When a component is deleted, its role references must also be updated accordingly.
- `implementation` refers to the program or model implementation. `protocol` specifies the interaction method, which may be `direct`, `tool_call`, `action_chunk`, `delegation`, or `events`. The actual combinations that are available depend on the protocols supported by the Runner.
- `agent.role` selects the model service binding, `allowed_tools` restricts the tools the Agent can invoke. The tool executor validates parameters and budget. `--dry-run` is used to check the configuration; real execution is required to verify the effects of external services and methods.

[Configuration Field Template](template.yaml) · [Service and Role Binding](../runtime/services/README.md) · [Workflow Registration](../orchestration/registry.py)

## Modify a reference method

| Method | Key Modifications |
| --- | --- |
| [RoboProbe](robo_probe/README.md) | `components.policy.execution.prompt_files` controls the prompt files used for execution, and `memory.py` selects the historical index. |
| [RoboICL](robo_icl/README.md) | `components.history.memory` sets the history selection, `components.policy.execution` sets the number of demonstrations and action window. |
| [PyRUA-Lean](pyrua_lean/README.md) | `components.coder.execution.prompt_file` modifies the prompt used for each code commit. |
| [HexaShell](hexa_shell/README.md) | `components.coder.execution.system_prompt_files` selects the robot API documentation and determines the available capabilities for the code session. |
| [HarnessVLA](harness_vla/README.md) | Configure tasks and global experience, exploration epochs, and extractor |
| [EMERGE-Policy](emerge_policy/README.md) | Configure the prompt for the main agent and the verification role, as well as the recovery plan upon failure. |
| [Spotter](spotter/README.md) | Set screening, confirmation, repair, and review instructions in `components.reviewers.verification.supervision.prompt_files`. |
| [EmbodiedEVO](embodied_evo/README.md) | `components.executor.execution.code_session`: Specifies the execution code session for exploration or testing, and the writable, frozen knowledge directories. |

## Integrate your own implementation

| Expansion point | Implementation guidelines |
| --- | --- |
| Workflow | Factory returns an object with `context_kind` and `run(context)` methods, matching the runner's type. |
| Decision making and context | The Agent provides the `decide(...)` method, and the ContextBuilder provides the `build(...)` method. The history selector follows the current backend's history interface. |
| Validation and Learning | Online verification uses `verify(...)`, and independent extractors use `extract(evidence, ...)`; the main agent can also generate knowledge from feedback, which is then saved by the knowledge tool. |
| Assembly | The general Agent backend supports Python factory construction components; other backends follow their respective action, conversation, or supervision protocols. |

Custom factory execution of trusted Python code. Component service permissions, execution budget, and read/write constraints on frozen knowledge are checked by the corresponding backend. When accessing upstream methods, explicitly state the fixed version, portability, or independent implementation scope and license in the method README. [Workflow Development](../orchestration/README.md) · [Source and License](../../docs/provenance/README.md)
