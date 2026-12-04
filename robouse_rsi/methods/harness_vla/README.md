# HarnessVLA: use experience to select primitives and policies

**Paper:** [arXiv:2607.08448](https://arxiv.org/abs/2607.08448) · **Original Code:** [RLinf/RPent](https://github.com/RLinf/RPent) · **License and Adaptation:** [Source Information](#upstream-source-and-implementation-scope)

The `harness_vla` agent reads experience on demand and chooses between perception primitives, motion primitives, and a frozen VLA policy. Each trajectory records tool feedback. A separate knowledge base stores task experience and global rules across episodes. By default, the agent goes straight to execution. Exploration and summarization can be enabled independently.

## Set up and run

The default [settings.yaml](settings.yaml) uses LIBERO-PRO, a native model tool session, Pi0.5, and SAM3. Prepare the simulator, weights, and service environments using the [LIBERO-PRO guide](../../../docs/experiments/libero-pro.md), then set paths and connections in [runtime.yaml](runtime.yaml).

```bash
python -m robouse_rsi methods run harness_vla --dry-run
python -m robouse_rsi methods run harness_vla
python -m robouse_rsi ui
```

The default experience directory is outside the source tree and starts empty. Set the directory explicitly to use existing experience. For RoboDojo, configure primitives and policy weights that match its action interface. [Native tool setup](../../../docs/experiments/native-tool-setup.md)

## Configuration files

| Setting | Location in [components.yaml](components.yaml) unless otherwise specified |
| --- | --- |
| Environment, Task, and Model Names | `environment` and `model` in [settings.yaml](settings.yaml) |
| Control commands and allowed tools | `components.controller.agent` |
| Public Primitive Schema | Tool presets referenced by `defaults` in [settings.yaml](settings.yaml) |
| VLA and observation format | `components.vla.execution.policies` |
| Segmentation service and cameras | `components.executor.execution.perception` |
| Policy Skill budget and termination rules | `components.executor.execution.skills` |
| Online history and experience library | `components.history.memory` and its `experience` settings |
| Physics step, decision, and tool budget | `components.executor.execution` |
| Explore, summarize, and count | `components.exploration.learning` |

The model selects primitives or policies based on the [main Agent instruction](prompts/controller.md). Skills such as `pi0_pick` combine policy calls with stop rules. After the skill returns, the system reads the new observation to determine if the object is in the gripper, and then selects the next step.

## Episode memory and cross-episode knowledge

Each trajectory records the full tool interaction, including the request, observations before and after execution, actual steps, and internal trace. The experience library uses the following layout.

```text
MEMORY.md                       Index of global and task-family entries
 global/*.md                    General operations, perception, and lessons from failures
 task-family/*.md               Task-family experience
 task-specific/<cell>.json      Successful attempts for this task
 task-specific/<cell>_recipe.jsonl
 _internal/inbox/<cell>/*.md     Drafts from the current exploration
```

The agent reads text files or directories as needed using `read_text_file/list_dir`, without preloading the entire experience library into the context by default. Evaluation is read-only; exploration is restricted to writing to its own draft area. The path and content hash of the read records are preserved. Published content retains the original text, accumulated evidence, and is saved separately for conflicting content; successful recipes and failed lessons are handled individually.

## Explore, summarize, and test with read-only knowledge

`components.exploration.learning` default:

```yaml
explore_before_execute: false
summarize_experience: false
attempts: 3
distiller_role: distiller
```

- Two shutdowns: execute the task only once.
- Enable `explore_before_execute`: explore first, then freeze knowledge, and execute in a read-only session with a new conversation.
- Enable `summarize_experience`: Extract and validate draft from trial evidence calls before publishing.
- Enable summary only: Execute and update experience, without additional test phase.

Summarization must be bound to a `distiller` model role, or provide an implementation of an extractor that can perform `extract(...)` to generate summaries. Do not invoke the summarization model when summarization is disabled; do not treat empty snapshots as learning outcomes when no publishable knowledge is available.

[campaign.py](campaign.py) converts only these settings to public stage configurations; execution, extraction, permissions, and freezing are provided by Orchestration, Learning, and Memory, respectively. Record observations for repeated task runs and unseen scenario transfer should be reported separately.

## Freeze plans and inspect results

Trajectories containing real segmentation, localization, and successful execution evidence can be generated for relative action plans using `python -m robouse_rsi memory freeze`; during replay, relocalization is performed using relative offsets, avoiding repetition of old absolute coordinates. See the [Native Tool Guide](../../../docs/experiments/native-tool-setup.md) for preparation and replay configuration.

In the viewer, follow knowledge reads, tool selections, VLA inputs and outputs, and execution feedback. Use the environment score for the outcome and the recorded knowledge snapshot to check which version the test used.

The native SDK manages conversation history but cannot attach structured Agent WorkingContext. The implementation of model calls, tool interfaces, and freeze plans is not equivalent to the success rate reported in the reproduced paper. The source and modification scope of the RPent reference implementation are detailed in [NOTICE](../../../THIRD_PARTY_NOTICES.md#rpent).

## Upstream source and implementation scope

### RoboCasa Target50

Set `policy_max_chunks` and `policy_window` on `KitchenTools` to control how long OpenWAM can act before returning to the planner. Target50 defaults to 40 chunks of 8 control steps. Setting only the window requests one chunk. Setting only the chunk limit keeps the 8-step window. Each tool result records the effective limits and the number of steps applied.

RoboCasa is designed to be used with [build_runner](robocasa/controller.py) to assemble the RoboUse-RSI's `NativeToolAgent` and `AgentRunner`. The caller provides the model session, freeze strategy, current task memory, and experiment recorder. The controller uses [RoboCasa evaluation prompt](prompts/robocasa_target50.md) to locate the `agentview`, `navview`, and `wrist`, supporting world coordinate queries, mobile base movement, and mechanical arm operations, as well as two strategies for limiting the full-body and base constraints. The instructions passed to the strategy are derived from the complete task text in the environment.

The adapted motion primitives, camera geometry, environment construction, and prompt templates originate from the RoboCasa implementation in [RLinf/RPent](https://github.com/RLinf/RPent/tree/d59dbd2ba5ea2c440222ae200e5f451707e739cf/robots/robocasa), licensed under Apache-2.0. The formal task list, policy checkpoints, and API connections are assembled by the experiment entry point.

| Project | Explanation |
| --- | --- |
| Reference version | [`0e406bb96d67`](https://github.com/RLinf/RPent/tree/0e406bb96d670d0c18a4cea9a6ea047119661d19) |
| RoboUse-RSI Implementation | Adapt experience management, robot primitives, VLA stop rules, and frozen relative plans using shared components to organize exploration, extraction, and testing; do not import the RPent framework at runtime |
| License | [Apache-2.0](../../../LICENSE) · [License and Modification Notice](../../../THIRD_PARTY_NOTICES.md#rpent) |

When reproducing HarnessVLA, record the policy weights, scenario assets, and experience library version; default configuration starts from an empty experience library. Cite the original work when publishing results.
