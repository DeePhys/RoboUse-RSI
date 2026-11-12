# 动作与候选组件

| 文件 | 职责 |
| --- | --- |
| [conversion.py](../representations/conversion.py) | 校验双臂动作、增量/绝对位姿转换与动作张量转换 |
| [chunks.py](../representations/chunks.py) | 将原生动作封装为独立的 ActionChunk 快照 |
| `pose_control/`、`geometry3d.py` | IK、可达性预检查、接触/净空、抓持受阻与掉落反馈；通过注入的机器人连接执行，不持有仿真进程 |
| [candidates.py](../../execution/actions/candidates.py) | 请求候选、校验种子/形状/预测图像，按价值选择候选 |

这些组件不启动模型或仿真器。模型加载位于 `integrations/models/`，原生物理控制位于 `integrations/benchmarks/control/`；候选反复生成与实际执行由 `execution/actions/candidates_run.py` 组织。不同动作协议的维度与夹爪值域保持显式，不做无依据的通用转换。

模型接入见 [Models](../../integrations/models/README.md)，控制后端见 [Benchmarks](../../integrations/benchmarks/README.md)，向 LLM 暴露能力见 [Tools](../../execution/tools/README.md)。
