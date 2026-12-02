# PyRUA-Lean: persistent Python control

**Paper:** [arXiv:2610.01939](https://arxiv.org/abs/2610.01939) · **Original Code:** [DAGroup-PKU/PyRUA-Lean](https://github.com/DAGroup-PKU/PyRUA-Lean) · **License and Adaptation:** [Source Information](#upstream-source-and-implementation-scope)

`pyrua_lean` uses a next-cell loop: the model submits a Python snippet, the executor returns output, exceptions, and explicit requests, and the model decides the next code segment. Python variables and functions are preserved across cells; observations, control, checks, and local retries can be completed within a single cell.

## Set up and run

Requires RoboDojo, a matching Isaac Sim environment, an independent code policy interpreter, SAM3 weights, and a model service supporting image input and tool calls. VLA weights are not required for default direct control.

Prepare the simulator using the [environment guide](../../../environment/README.md). Install the `runtime,pyrualean` extras and compatible PyTorch and SAM3 versions in the policy environment. See the [model manifest](../../../environment/sources/model-sources.json) for pinned sources.

```bash
python -m robouse_rsi methods run pyrua_lean --dry-run
python -m robouse_rsi methods run pyrua_lean
```

Set `policy_python`, `sam3_checkpoint`, the model endpoint, and the name of the API-key environment variable in [runtime.yaml](runtime.yaml). Use `model_transport: codex` with a signed-in CLI, or configure an HTTP model service. Relative interpreter and SAM3 paths resolve against the configuration file. Keep the key itself in the environment.

The low-level entry provides startup checks and task coverage.

```bash
python -m robouse_rsi pyrualean --check
python -m robouse_rsi pyrualean --task general_pickup --capture-only --sim-python .venvs/robodojo/bin/python --data-root data/robodojo
```

`--check` checks import; `--capture-only` starts simulation with initial observation capture without calling the decision model. The two cannot replace full task execution.

## Customize the method

| Content | position in [components.yaml](components.yaml) (excluding the note) |
| --- | --- |
| Outer process coordination workflow | `components.loop.workflow` in [settings.yaml](settings.yaml) |
| Prompt | `components.coder.execution.prompt_file` |
| HTTP output token rate limit | `components.coder.execution.max_tokens` |
| episode and wall clock budget | `components.code_policy.execution.max_turns/max_wall_seconds` |

[prompts/controller.md](prompts/controller.md) inserts the execution contract, robot API, guidance, and task through `{{execution}}`, `{{api}}`, `{{knowledge}}`, and `{{task}}`. Add custom guidance to the template. The shared API supplies signatures and numeric limits.

`execution/code/dialogue/` manages code interaction, `execution/code/primitives/` provides primitives, and `execution/code/native/` coordinates independent policy processes with the simulation main thread. Model-generated code remains under model decision; the Python executor is responsible for execution and budgeting.

## Feedback and images

The model submits code with `python` and ends an attempt with `finish`. Use `print(...)` for text feedback and `robo.show(...)` to request images. The run records the full control trace; the model only receives requested frames.

A cell may execute multiple control steps, or simply query the state. Errors during execution do not undo previously performed actions; the feedback record logs the actual control steps and errors. Observations use publicly available RGB, robot body state, and task description, without providing hidden object positions or scores.

## Delegate to a VLA policy

After configuring the policy service, the model code can invoke:

```python
result = robo.pi0_pick(max_chunks=2)
print(result)
robo.show("cam_head")
```

When the `prompt` is omitted, the strategy receives the original task instruction. To delegate subtasks, pass the subtask text. Each delegation has its own chunk and step budget. After the capture stop rule is triggered, check the next frame observation to determine whether to continue, and the final score is provided by the environment.

```bash
python -m robouse_rsi launch --config robouse_rsi/recipes/launch/pyrualean_policy_robodojo.yaml --dry-run
```

This example also requires Pi0.5 weights and policy service. Default no-VLA settings should be reported separately from settings that enable delegation.

## Inspect results and supported features

`python -m robouse_rsi ui` can view code, standard output, exceptions, images, and real control intervals per cell, and associate them with corresponding model requests. Model self-descriptions such as `finish` do not override benchmark evaluation.

This entry runs RoboDojo online cells. Offline candidate programs evolve and Coder training require other workflows. Only run code from trusted sources; Python imports and built-in restrictions only constrain available interfaces.

[Source and License](../../../THIRD_PARTY_NOTICES.md#pyrua-lean) · [Format for Recording](../../runtime/RECORDING.md)

## Upstream source and implementation scope

| Project | Explanation |
| --- | --- |
| Reference version | [`a8ed9fab9084`](https://github.com/DAGroup-PKU/PyRUA-Lean/tree/a8ed9fab9084c971d684136faf6d21e1afabd5b0) |
| RoboUse-RSI Implementation | Import and adapt online cells, RoboDojo RGB primitives, and optional policy delegation; does not include PyRUA-RSI offline self-evolution or Coder training |
| License | [Apache-2.0](../../../LICENSE) · [NOTICE and Change Log](../../../THIRD_PARTY_NOTICES.md#pyrua-lean), including applicable RPent derivative licenses |

When citing PyRUA-Lean, please indicate the execution method, and report results for online Lean, offline fixed program, and trained Coder.
