# Robotics：公共机器人能力

公共感知、运动学和运动控制集中在本子系统，通过观测、机器人参数和注入的执行接口工作。这里不决定实验阶段、不管理 LLM 会话，也不启动仿真或模型服务。

| 目录 | 职责 |
| --- | --- |
| `perception/` | 分割结果处理、多视角定位、深度/几何测量和机器人遮挡 |
| `motion/` | 关节/末端目标编译、运动路径、IK 和位姿控制 |
| `representations/` | 动作块、位姿和坐标表示转换 |
| [guidance/](guidance/) | 面向模型的 ARX X5 关节与末端操作说明，包含坐标系、夹爪约定及安装几何 |

机器人几何、关节通道和控制限制来自 `config/robots`；第三方原生格式在 `integrations/benchmarks` 转换。部分算法仍针对双臂 ARX X5，接入其他机器人需要补充其参数和适配。

方法通过 Execution 使用这些能力。感知代码不反向依赖工具注册，运动学不从代码执行模块读取机器人常量。

[感知实现](perception/multiview/scene.py) · [运动控制](motion/README.md) · [整体架构](../README.md)
