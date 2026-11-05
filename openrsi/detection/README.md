# Detection：检测与证据

检测负责判断当前状态、事件或动作风险；不负责启动模型服务、执行动作或写入记忆。

| 文件 | 职责 |
| --- | --- |
| `types.py` | `DetectionInput → DetectionOutput`；结论、风险、置信度与调用状态分开表达。 |
| `pipeline.py` | `DetectorMonitor` 把检测器接入 `MonitorPipeline`，生成供 runtime 调度的建议；支持 off/passive/active。 |
| `screener.py` | 遥测规则与注入模型的风险筛查。 |
| `vlm.py` | 已确认失败后的原因诊断；有效 JSON 不等于发现失败。 |
| `telemetry.py` | 从遥测计算停滞、空抓等观测证据。 |
| `ik_continuity.py` | 检查 IK 关节目标连续性；记录通过注入的回调交给 runtime。 |
| `window_review.py` | 窗口筛查的输出 schema；修复计划 schema 属于 intervention。 |

`detected=True/False` 是该检测类别的结论，`None` 表示没有结论。
`status=ok/unknown/error` 分别表示正常返回、无法判断、调用异常。
`risk` 是 0–10 的风险评分，`confidence` 是可选的 0–1 置信度，二者不相互换算。
筛查类别为 `failure_risk`，不是已确认失败。诊断类别为 `diagnosis`，成功时也不重新声称检测到了失败。

`monitor_result()` 默认将检测命中转为 recover、未知/异常转为 interrupt。
active 模式由 runtime 交给 intervention；passive 仅记录，不改变执行。
旧监督脚本仍读取 `screen()` 的 flag/risk/why 格式，其中 flag 表示需要复核。

服务连接与副本选择在 `services/chat_client.py`，提示与证据排列在
`context/screening.py`、`context/diagnosis.py`。检测器通过注入的 service 调用模型，
本地模型或远程 API 的选择由 services 负责。
`config/defaults/detection.json` 保存默认设置和提示；runtime 可通过
`OPENRSI_DETECTION_CONFIG=/path/detection.yaml` 加载设置，原有 SCREENER_HOST、
QWEN_PORTS 等显式环境设置继续覆盖文件中的对应值。

仿真特权真值评估迁至 `runtime/evaluation/oracle.py`，不能作为在线模型证据。
