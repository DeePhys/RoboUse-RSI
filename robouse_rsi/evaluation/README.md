# Evaluation: detection, verification, and experiment results

This subsystem converts real-world execution evidence into risk assessments, result verifications, and experimental comparisons. Detection results are evidence; whether to retry, take over, or terminate is determined by the Orchestration.

| Table of Contents | Responsibilities |
| --- | --- |
| `detection/` | Risk screening, telemetry rules, action tracking, IK continuity, and grasp stop detection |
| `verification/` | Subgoal validation based on observations and tool receipts |
| `records/` | Experiment findings, interaction pairing, state, attachments, video, exported episode records, and method state retrieval |
| `metrics/` | Trajectory aggregation, dimension scoring, and token usage |
| `comparison/` | Pairwise analysis and acceleration evaluation; the acceleration runner and pure analysis are located in separate modules |
| [recovery/](recovery/) | Restore anchor points, replay failed scenarios, and evaluate different repair branches |
| `runners/` | Native benchmark evaluation, branch comparison, explicit post-review and screening service orchestration |
| `visualization.py` | Timeline, video, and keyframe output |

`records/` and pure metrics do not invoke the model, do not start simulation, and do not control the robot; the UI only reads evidence from this side. `runners/` and `comparison/acceleration.py` are entry points for actively running experiments, requiring explicit invocation.

The standard and state-tracking RoboCasa evaluation share `runners/robocasa_batch.py`, uniformly validating configurations, setting episode seeds, shutting down environments, and saving results and videos. Each evaluation implements single-episode data collection, separately handling observations, actions, and tracking labels.

Errors, timeouts, or missing scores are not counted as failed tasks; results are retained as unknown. Accelerated evaluation requires complete pairing and simultaneous reporting of success rate, execution status, and workloads, and does not count incomplete runs toward the acceleration factor.

Failure diagnosis model input uses `context/assembly/diagnosis.py`, model detection is performed in `detection/vlm.py`, and the process of converting diagnosis to repair actions is handled in `orchestration/recovery`. Diagnosis inputs and the resulting actions are assigned to Context and Orchestration, respectively.

Run `python -m robouse_rsi analysis status runs` from the project root directory to check the progress; see the guide below for offline analysis commands and required recording formats.

[Record Reading](records/README.md) · [Accelerated Evaluation](../../docs/experiments/inference-acceleration.md) · [Format of Recorded Observations](../runtime/RECORDING.md)
