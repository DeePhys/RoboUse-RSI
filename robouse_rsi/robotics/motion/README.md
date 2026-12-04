# Motion control and kinematics

This directory converts joint or end-effector targets into executable control inputs for the robot, providing reachability and motion feedback. The caller is responsible for environment lifecycle, action budgeting, and task success determination; this directory does not load models or start simulation.

| Entrypoint | Purpose |
| --- | --- |
| `joint_targets.py` | Joint Target Processing |
| `cartesian.py` | Cartesian goal and control conversion |
| `x5_kinematics.py` | ARX X5 Kinematics |
| `pose_control/` | Pose Control, Inverse Kinematics, Robot Geometry, and Driver Interfaces |
| `shell_motion/` | Shell robot motion and geometric implementation required for operation |
| [representations/conversion.py](../representations/conversion.py) | Validate actions and convert between incremental and absolute poses |
| [representations/chunks.py](../representations/chunks.py) | Action block snapshot |

Before use, provide joint channels, motion limits, coordinate conventions, and execution interfaces consistent with the robot. Some implementations are tailored for the dual-arm ARX X5; changing the robot cannot be done by merely renaming the display. Native control adaptation is detailed in [Benchmarks](../../integrations/benchmarks/README.md).

The execution strategy is invoked via [Tools](../../execution/tools/README.md) or through code sessions. IK rejects, target not reached, and control anomalies require returning to the caller; success cannot be determined solely from function returns. Action dimensions, quaternion ordering, units, and gripper value ranges are defined by specific protocols and cannot be directly reused across protocols.

Candidate strategy selection belongs to [Execution](../../execution/README.md), not kinematics: `execution/actions/candidates.py` validates and selects candidates, `candidates_run.py` organizes generation and execution.
