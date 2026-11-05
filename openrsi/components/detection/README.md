# Detection：检测与证据

检测负责判断当前状态、事件或动作风险；不负责启动模型服务、执行动作或写入记忆。

| 文件 | 职责 |
| --- | --- |
| `subgoal.py` | `SubgoalVerifier` 根据 `DecisionInput` 中的观测和工具反馈返回 `passed/failed/unknown` 与证据；不计恢复次数、不决定停止。 |
| `types.py` | `DetectionInput → DetectionOutput`；结论、风险、置信度与调用状态分开表达。 |
| `pipeline.py` | `DetectorMonitor` 把检测器接入 `MonitorPipeline`，生成供 runtime 调度的建议；支持 off/passive/active。 |
| `screener.py` | 遥测规则与注入模型的风险筛查。 |
| `vlm.py` | 已确认失败后的原因诊断；有效 JSON 不等于发现失败。 |
| `telemetry.py` | 从遥测计算停滞、空抓等观测证据。 |
| `action_tracking.py` | 根据目标与真实机器人状态计算跟踪回执和中断依据。 |
| `ik_continuity.py` | 检查 IK 关节目标连续性；记录通过注入的回调交给 runtime。 |
| `window_review.py` | 窗口筛查的输出 schema；修复计划 schema 属于 intervention。 |

`detected=True/False` 是该检测类别的结论，`None` 表示没有结论。
`status=ok/unknown/error` 分别表示正常返回、无法判断、调用异常。
`risk` 是 0–10 的风险评分，`confidence` 是可选的 0–1 置信度，二者不相互换算。
筛查类别为 `failure_risk`，不是已确认失败。诊断类别为 `diagnosis`，成功时也不重新声称检测到了失败。

`monitor_result()` 默认将检测命中转为 recover、未知/异常转为 interrupt。
active 模式由流程交给 intervention，再由 Runtime 执行；passive 仅记录，不改变执行。是否在执行前/后检查、多久筛查一次、连续几次报警才升级，属于 `methods` 的流程配置。
旧监督脚本仍读取 `screen()` 的 flag/risk/why 格式，其中 flag 表示需要复核。

服务连接与副本选择在 `runtime/services/chat_client.py`，提示与证据排列在
`components/context/screening.py`、`components/context/diagnosis.py`。检测器通过注入的 service 调用模型，
本地模型或远程 API 由服务配置选择，经 `integrations/providers` 接入。
`config/defaults/detection.json` 保存默认设置和提示；runtime 可通过
`OPENRSI_DETECTION_CONFIG=/path/detection.yaml` 加载设置，原有 SCREENER_HOST、
QWEN_PORTS 等显式环境设置继续覆盖文件中的对应值。

仿真特权真值评估迁至 `runtime/evaluation/oracle.py`，不能作为在线模型证据。

## 检测结论如何驱动流程

例如检测器依次给出风险 `8、3、9、8`，阈值为 7、连续次数为 2 时，`methods/policies.py` 中的 `ConsecutiveRisk` 在第二次清空计数，在第四次触发专家。检测器不负责保存这个升级计数。

`EpisodeWorkflow` 按动作执行前后调用检测；`WindowSupervisionWorkflow` 按窗口安排筛查、异步结果处理和修复后验证。两者调用时机不同，可以复用检测能力，但必须匹配各自执行上下文。规则替换方法见 [Methods 指南](../../methods/README.md#扩展流程)。
