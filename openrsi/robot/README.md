# robot：模型适配与机器人动作表示

本层把原生模型、模型观测和输出动作接入 OpenRSI，不管理一条任务的对话、记忆、监控或执行循环。

| 文件 | 职责 |
| --- | --- |
| `model.py` | 原生策略的 reset/update_obs/get_action/close 生命周期 |
| `loading.py` | 延迟加载原生模型，导入前检查 benchmark 兼容性 |
| `models/` | Pi0.5、OpenWAM 等模型适配，以及各自的观测/机器人状态转换 |
| `actions.py`、`action_chunks.py` | 校验和转换模型动作，创建独立动作快照 |
| `candidates.py` | 候选生成请求、种子/形状校验、价值排序及预测图片映射 |
| `perception/` | 机器人相关感知计算 |

部署目录定义在 `config/policies.py`。`robot.loading.load_model()` 只加载原生模型；ICL 是由 `runtime/launch/policy.py` 组装的工作流，其对话、记忆反馈和预算位于 `runtime/icl/`。
候选动作的反复生成、执行与终止判断位于 `runtime/candidate_loop.py`。

机器人和 benchmark 的观测格式转换保留为显式适配；模型兼容性不代表任意 checkpoint 都能执行该任务。
本层不得依赖 runtime、cli、agent、context、memory、detection 或 intervention；架构测试检查此方向。
