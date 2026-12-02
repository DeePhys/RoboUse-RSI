# Robotics: shared robot capabilities

The public perception, kinematics, and motion control are handled by this subsystem, operating through observations, robot parameters, and injected execution interfaces. This system does not manage experiment stages, does not handle LLM sessions, and does not initiate simulation or model services.

| Table of Contents | Responsibilities |
| --- | --- |
| `perception/` | Segmentation result processing, multi-view pose estimation, depth/geometric measurement, and robot occlusion |
| `motion/` | Joint/End-effector Goal Compilation, Motion Path, IK, and Pose Control |
| `representations/` | Action blocks, pose, and coordinate representation conversion |
| [guidance/](guidance/) | Model-Based ARX X5 Joint and End-Effectors Instructions, Including Coordinate Systems, Gripper Convention, and Installation Geometry |

Robot geometry, joint channels, and control limits are sourced from `config/robots`; third-party native formats are converted via `integrations/benchmarks`. Some algorithms are still tailored for the dual-arm ARX X5; additional parameters and adaptation are required for other robots.

The methods use these capabilities through Execution. Perception code does not reverse-depend on tool registration, and kinematics does not read robot constants from the execution module.

[Perception Implementation](perception/multiview/scene.py) · [Motion Control](motion/README.md) · [Overall Architecture](../README.md)
