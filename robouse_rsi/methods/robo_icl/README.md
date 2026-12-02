# RoboICL: expert demonstrations and interaction history

**Paper:** [arXiv:2609.34261](https://arxiv.org/abs/2609.34261) · **Original Code:** [Mosi-AI/RoboICL](https://github.com/Mosi-AI/RoboICL) · **License and Adaptation:** [Source Information](#upstream-source-and-implementation-scope)

`robo_icl` enables the model to generate action blocks by synthesizing actions from expert trajectories, selected online history, and current observations. Each model call simultaneously handles local planning and action generation; the program is responsible for selecting memories, validating actions, and executing them. The default configuration is 1-shot, without requiring the generation of Skill/Lesson or updating model parameters.

## Set up and run

Requires RoboDojo, a compatible simulation environment, available vision-language model service, and expert trajectories with consistent action protocols. First, prepare the resources according to the [Environment Guide](../../../environment/README.md), then run from the repository root directory:

```bash
python -m robouse_rsi methods run robo_icl --dry-run
python -m robouse_rsi methods run robo_icl
python -m robouse_rsi ui
```

Preview only checks the configuration. The default task is `align_blocks`; when running other tasks, it also checks the demonstration source, camera information, action length, and task configuration, and cannot directly inject demonstrations into different control protocols.

## Configure the method

| Modify the content | position in [components.yaml](components.yaml) (excluding the note) |
| --- | --- |
| Tasks, Seeds, and Layout | `environment.task/seed/layout` in [settings.yaml](settings.yaml) |
| zero-shot / 1-shot | `components.policy.execution.shots`: currently supports 0 or 1 |
| Expert Trajectory Directory | `components.policy.execution.reference`; explicitly specified when no bundle is built-in |
| anchor parameter | `components.history.memory.count/retain_latest` |
| Strategy History Capacity | `components.policy.execution.memory_capacity` matches the selector's memory capacity. |
| Action length per generation | `components.policy.execution.action_horizon` |
| Model Serving and Inference Levels | `components.policy.execution.provider/reasoning_effort` |
| Control and Memory Prompt | `components.policy.execution.prompt_files` |

[runtime.yaml](runtime.yaml) specifies the underlying startup entry point. For details on method copying, configuration inheritance, and additional budget settings, see the [Method Guide](../README.md).

## How a decision is made

```text
Fixed task and expert demonstration + selected history / GAP + current observation
  → model generates an action chunk
  → executor validates and executes the valid prefix
  → record actual steps, rejection reasons, and new observations in memory
  → select context for the next decision
```

Anchor retains the entire interaction segment within the controlled interval, with the most recent fragment optionally retained separately; the omitted interval is described using GAP, and the original archive remains unchanged. Fixed expert demonstration and online history are separately organized.

## Customize prompts or algorithms

- [prompts/controller.md](prompts/controller.md): Control instructions.
- [prompts/memory.md](prompts/memory.md): How to explain demonstration, history, and GAP.
- [memory.py](memory.py): anchor selection specific to the `schedule()` / `build()` implementation methods.
- [policy.py](policy.py): `create_memory()`, `prepare_context()`, `_request_inputs()` integrate memory, demonstration, and input requests; `_tools()`, `_convert_tensor()` define action protocols.
- [prompts/render.py](prompts/render.py): Select a template and insert the common execution contract.

Shared action dialogue is in `execution/policies/action_dialogue.py`, model requests are in `model_session.py` / `requests.py`, demonstration validation is in `integrations/benchmarks/references/robodojo/`. Custom selectors do not require copying services, retrying, execution budget, or recording implementation.

## Inspect and compare results

In the viewer, expand the model input to verify the expert image and historical fragments, then compare them with the actual control steps and scores recorded in the environment feedback. The predicted number of actions may not equal the executed number of actions; the controller may reject or truncate action blocks.

Compare 1-shot with zero-shot by fixing task, seed, layout, model, tools, and budget, and only varying the demonstration settings. In the first model request, examine the expert trajectory, and compare the final success rate on the paired layout. Default configuration executes actions in blocks, and reuse of the action gate after each action is disabled by default.

[Method Extension](../README.md) · [Format of Recorded Observations](../../runtime/RECORDING.md)

## Upstream source and implementation scope

| Project | Explanation |
| --- | --- |
| Reference version | [`17b379a6deea`](https://github.com/Mosi-AI/RoboICL/tree/17b379a6deea33f71bd31e05bd60d1daf627acfb) |
| RoboUse-RSI Implementation | Adapter expert context, anchor/GAP history selection, and action generation protocol; use shared memory, model service, and benchmark interface, without importing RoboICL at runtime |
| License | [MIT](../../../licenses/RoboICL-MIT.txt). The files `policy.py` and `memory.py` retain the source revision and adaptation notices. |

When using the 1-shot configuration, prepare expert trajectories separately. When reporting results, cite RoboICL and specify the demonstration source, historical selection strategy, and test layout.
