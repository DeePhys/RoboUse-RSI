# 运动控制与运动学

本目录把关节目标或末端目标转换为机器人可执行的控制输入，并提供可达性和运动反馈。调用方负责环境生命周期、动作预算和任务成功判定；本目录不加载模型或启动仿真。

| 入口 | 用途 |
| --- | --- |
| `joint_targets.py` | 关节目标处理 |
| `cartesian.py` | 笛卡尔目标和控制转换 |
| `x5_kinematics.py` | ARX X5 运动学 |
| `pose_control/` | 位姿控制、IK、机器人几何及驱动接口 |
| `shell_motion/` | Shell 机器人操作所需的运动与几何实现 |
| [representations/conversion.py](../representations/conversion.py) | 动作校验与增量/绝对位姿表示转换 |
| [representations/chunks.py](../representations/chunks.py) | 动作块快照 |

使用前需要提供与机器人相符的关节通道、运动限制、坐标约定和执行接口。部分实现针对双臂 ARX X5；更换机器人不能只修改显示名称。原生控制适配见 [Benchmarks](../../integrations/benchmarks/README.md)。

执行策略通过 [Tools](../../execution/tools/README.md) 或代码会话调用这些能力。IK 拒绝、目标未到达和控制异常需要返回调用方；不能只凭函数返回就判断任务成功。动作维度、四元数顺序、单位和夹爪值域由具体协议规定，不能跨协议直接复用数组。

候选策略选择属于 [Execution](../../execution/README.md)，不属于运动学：`execution/actions/candidates.py` 校验和选择候选，`candidates_run.py` 组织生成与执行。
