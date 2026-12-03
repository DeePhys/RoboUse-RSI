# HexaShell: robot APIs and persistent code cells

**Paper:** [arXiv:2610.23479](https://arxiv.org/abs/2610.23479) · **Original Code:** [HexaFuture/HexaShell](https://github.com/HexaFuture/HexaShell) · **License and Adaptation:** [Source Information](#upstream-source-and-implementation-scope)

This package is the **standard general-tool adaptation** inside RoboUse-RSI. The pinned
[official standard runtime](../hexa_shell_standard/README.md) and the earlier
[Preview frozen task tools](../hexa_shell_preview/README.md) have separate method names,
source versions, launchers and evaluation records. See [edition selection](../../../docs/experiments/hexashell-editions.md).

`hexa_shell` enables the model to write Python control programs using a clear robot API. The executor maintains state across cells, returning perception, motion feedback, and image requests; context components control which images are retained. By default, no existing tasks are loaded, and no new skills are automatically generated or published.

## Set up and run

Requires RoboDojo ARX X5 simulation, independent policy interpreter, SAM3 weights, and robot geometric assets. The model defaults to the Codex accessible via the local machine, and can be configured to use an HTTP service.

```bash
python -m pip install -e '.[runtime,hexashell]'
python -m robouse_rsi assets download --manifest assets/manifests/robodojo_robot_geometry.json --destination data/robot_models/robodojo-x5 --receipt data/robot_models/robodojo-x5/download.json
python -m robouse_rsi methods run hexa_shell --dry-run
python -m robouse_rsi methods run hexa_shell
```

Modify the policy interpreter, SAM3 path, and model channels in [runtime.yaml](runtime.yaml) before running; install required dependencies in the strategy environment. For simulation and model deployment, see the [environment guide](../../../environment/README.md). Use `python -m robouse_rsi hexashell --check` to import and verify availability; tasks can be selected via the underlying entrypoint with the `--task` flag.

## Configuration reference

| Content | position in [components.yaml](components.yaml) (excluding the note) |
| --- | --- |
| Workflow | `components.loop.workflow` in [settings.yaml](settings.yaml) |
| Role and Tool Usage Guidelines | `components.coder.execution.system_prompt_files` |
| Enabled API | `components.code_policy.execution.robot_api` |
| Image window | `components.images.execution.images_max/images_low` |
| Model Epochs and Total Time | `components.code_policy.execution.max_turns/max_wall_seconds` |

The prompt is divided into [rules](prompts/rules.md), [world](prompts/world.md), [api](prompts/api.md), [perception](prompts/perception.md), [actions](prompts/actions.md), and [verification](prompts/verification.md). `{{robot_api}}` is generated from the actual registered interfaces; any unexposed API is rejected before the host dispatches it. Additionally, new names must implement corresponding proxies, hosts, and result contracts.

## Robot API

| Interface | Purpose |
| --- | --- |
| `goto / gripper / home / wait` | Motion, gripper, reset, and wait |
| `find / measure` | Candidate segmentation, multi-view size and pose estimation, object tracking |
| `to_world / to_pixel` | Public image to geometric coordinate transformation |
| `state / image / look / camera` | Robot state, image feedback, visualization, and camera information |

The model top-level calls `python` or `finish`; multiple `robot.*` calls are allowed within a single cell. `goto(dry_run=True)` only checks reachability and path; execution failure, blocking, or dropping are respectively handled by `NotExecuted / Blocked / Dropped` to interrupt the current cell, allowing the model to re-examine and adjust its observations.

## Images and skill instructions

When adjusting the image window, you can set the number of images and the byte limit. The model always sees a fixed initial image; earlier ordinary images that are removed from the window leave text placeholders. The complete image and the corresponding call can be viewed in the episode record.

To reuse a skill description, specify a `skill_file` for the text file, and optionally a `score_file` for scoring notes. The run records save the source of the recording and the SHA-256 hash. When reusing a draft from a previous episode summary, first select the file, then reference it in the new configuration. The model reads these files as text guidance.

## Extensions and recording

The shared workflow is in `orchestration/workflows/robot_cells.py`, the assembly execution is in `execution/code/cells/`, the API is in `execution/tools/robot_cells.py`, motion and perception are in `robotics/`, and the image window is in `context/assembly/image_window.py`. Only these capabilities are configured.

`python -m robouse_rsi ui` displays the code, output, exceptions, API calls, and control interval for each cell. The requested image is recorded separately from the image submitted to the model. The `finish` flag indicates stopping the attempt; task success is determined by the benchmark.

## Shell mode

Another entry point is managed by an external coding agent, which controls the shell, files, and tool cycles.

```bash
python -m robouse_rsi hexashell --mode shell --config "${ROBOUSE_RSI_ASSETS}/robouse_rsi/config/hexashell.example.json" --task general_pickup
```

It requires Codex CLI and bubblewrap, accessed via the `robo` command to interact with the robot; unlike the Python namespace cells protocol with a persistent namespace, the SDK does not treat public session events as complete training dialogues when the internal complete model context is not visible. Task-specific toolkits must be explicitly downloaded and configured with `source_root`.

Current cells are adapted for RoboDojo ARX X5; other benchmarks require corresponding control and calibration adaptation. [Source and License](../../../THIRD_PARTY_NOTICES.md#hexashell)

## Upstream source and implementation scope

| Project | Explanation |
| --- | --- |
| Reference version | General cells: [`e0190ddb7579`](https://github.com/HexaFuture/HexaShell/tree/e0190ddb757955131578e9f9071f4ee8e7113f7a); old shell tools: [`d1a2a24dc4c5`](https://github.com/HexaFuture/HexaShell/tree/d1a2a24dc4c528a652b359fd689398530ef941d8) |
| RoboUse-RSI Implementation | Migrate and adapt to the general robot API, perception, motion, and image windows; the old shell uses a separate entry point and optional external toolkits, without the original complete tool evolution cycle |
| License | [Apache-2.0](../../../LICENSE) · [Attribution](../../../THIRD_PARTY_NOTICES.md#hexashell) · [Upstream notices](../../../NOTICE) · [Source file mappings](../../../docs/provenance/integration-sources.json) |

When referencing HexaShell, please cite the version used. The Preview leaderboard also requires corresponding tasks, skill, and run configurations. General cells provide a basic robot interface. Tasks, skills, and historical episodes must be prepared separately.
