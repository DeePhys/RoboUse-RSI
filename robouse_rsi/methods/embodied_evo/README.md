# EmbodiedEVO: explore, freeze, and reuse knowledge

**Paper:** [arXiv:2610.18867](https://arxiv.org/abs/2610.18867) · **Original Code:** [Einsia/EmbodiedEvo](https://github.com/Einsia/EmbodiedEvo) · **License and Adaptation:** [Source Information](#upstream-source-and-implementation-scope)

`embodied_evo` is written by the coding agent during the Playground phase, to control the embodied agent, observe physical feedback, and write to Skill/Lesson files; after knowledge is frozen, new test sessions are read-only to these files. The main agent simultaneously handles decision-making and knowledge extraction, while the program components are responsible for execution, versioning, and permissions.

## Set up and run

The default [settings.yaml](settings.yaml) is the short Playground configuration for LIBERO spatial task 0, requiring corresponding simulation assets and a vision-language model service. Set the service in [runtime.yaml](runtime.yaml) and select the knowledge directory and budget in [components.yaml](components.yaml).

```bash
python -m robouse_rsi methods run embodied_evo --dry-run
python -m robouse_rsi methods run embodied_evo
```

Preview does not start the environment or model; actual execution requires the [environment](../../../environment/README.md) to be fully prepared. RoboDojo uses the attached host configuration embodied_evo.robodojo.example.json (external resource `robouse_rsi/config/embodied_evo.robodojo.example.json`), which is used to start `serve robodojo --rollout agent` via a matching simulator interpreter, rather than running the attached configuration as an independent environment.

## Configure the method

| Content | position in [components.yaml](components.yaml) (excluding the note) |
| --- | --- |
| Agent Instructions | `components.controller.agent.instructions_file` → [controller.md](prompts/controller.md) |
| Allowed execution and knowledge tools | `components.controller.agent.allowed_tools` |
| Playground / Test | `components.executor.execution.code_session.phase` |
| Work library and frozen library | `code_session.knowledge_root/frozen_root` |
| Number of cells, single timeout, physical steps, and total time | `code_session.max_executions/timeout/max_steps/wall_timeout` |
| Published by Agent or outer layer | `code_session.publication` |
| Total decision, tool invocation, and policy step budget | `components.executor.execution` |

All `code_session.*` entries are located under `components.executor.execution.code_session`. The test configuration must also be adjusted to synchronize tool permissions and knowledge directories, not just the phase.

## Control programs

`python.execute` uses a persistent Python namespace, exposing `get_instruction()`, `get_observation()`, `step(action)`, and a `reset()` method constrained by stages. Each `step` executes at most one native control step. Variables and functions are preserved across commits, and recorded actions are retained before any error occurs.

Each commit is saved in `programs/code-NNNN.py` and the feedback JSON; `programs/workspace/solution.py` is the latest working version. In the run log, you can compare the same code commit, observations, and execution feedback. One cell, one model call, and one control step are counted separately.

RoboDojo's rigid body playground resets the initial physics snapshot and limits for actions in the current scene, while preserving Python variables. Submission counts, cumulative control time, and wall-clock time continue to be charged. Snapshotting of fabrics or fluids is not supported. Other environments are only enabled after reliable scene recovery is achieved. The test environment is always prohibited from reset.

## Knowledge lifecycle

1. Playground uses `knowledge.write` to write relative paths such as `skills/` or `lessons/`, preserving the version and content summary.
2. `knowledge.freeze` creates a new snapshot with content hash, preventing overwriting existing snapshots; the Campaign can also be responsible for freezing.
3. For testing, set `phase: test`, use a frozen knowledge directory, and start in a new working directory. The test phase disables write, freeze, and reset operations.
4. New Agent, new Python namespace, and new simulation environment reading frozen knowledge. Skill source code must be explicitly loaded or submitted and re-initialized in the new program.

Knowledge snapshots do not carry variables, model history, or physical state from the Playground. Verify the same snapshot before and after the test. Fixed knowledge is explicitly provided as input in the Test, and does not implicitly disappear due to recent history truncation.

Preview the included Playground → freeze → Test configuration, which reuses the [agent configuration](../../recipes/experiments/embodied_evo.agent.yaml) on LIBERO spatial tasks 0 and 1:

```bash
python -m robouse_rsi campaign --config robouse_rsi/recipes/experiments/embodied_evo.campaign.yaml --dry-run
```

After preparing the scene and service, remove --dry-run. Stage settings and output directory refer to [Research Workflow](../../../docs/experiments/research-workflows.md).

## Compare experience conditions

Compare without knowledge, extract knowledge, and publish the complete Playground history, ensuring consistency in tasks, models, and scenarios with the Test budget. The complete public history can be exported using `robouse_rsi.evaluation.records.embodied_evo_history.export_public_history`, and loaded explicitly into the `code_session.context_file/context_sha256` within the Test. This condition uses empty Skills/Lessons snapshots, avoiding mixing experience sources.

Exported public history includes executed control code and experience written by the agent, but does not include hidden simulation state or model system messages. To assess whether a snapshot is helpful, run an empty snapshot group and the snapshot group on a layout not involved in exploration separately. [Pairwise experiment](../../../docs/experiments/paired-knowledge.md)

Code execution reuse is handled by `execution/code/session.py`, knowledge permissions and versions in `context/knowledge/`, and stage orchestration in `orchestration/campaign/`. No original project Docker orchestration, non-rigid reset, or automatic large-scale migration evaluation is provided. Source scope details see [Integration Guide](../../../docs/provenance/integration-sources.json).

## Upstream source and implementation scope

| Project | Explanation |
| --- | --- |
| Method Reference Version | [EmbodiedEvo `689a09b419d2`](https://github.com/Einsia/EmbodiedEvo/tree/689a09b419d2555bf94f7345f58c62969a43739e) |
| RoboUse-RSI Implementation | Implement Playground, knowledge snapshot, and new test session independently using publicly available methods, reusing shared code execution and stage scheduling. |
| License Boundary | The upstream project-wide license is unresolved. This independent implementation excludes upstream code, prompts, task recipes, and learned Skills/Lessons. See the [integration record](../../../docs/provenance/integration-sources.json) for details. |

When citing EmbodiedEvo, please note the independent implementation using RoboUse-RSI, as well as the scenarios, budget, and snapshot versions for Playground and Test. See the table above for conditions regarding upstream code usage.
