# Evaluation：判断、验证与实验评估

本子系统把真实执行证据转换为风险判断、结果验证和实验比较。检测结果是证据；是否重试、接管或结束由 Orchestration 决定。

| 目录 | 职责 |
| --- | --- |
| `detection/` | 风险筛查、遥测规则、动作跟踪、IK 连续性与抓取停止判断 |
| `verification/` | 基于观测和工具回执的子目标验证 |
| `records/` | 实验发现、交互配对、状态、附件、视频、训练记录和方法状态读取 |
| `metrics/` | 轨迹汇总、维度评分及 token 用量 |
| `comparison/` | 成对结果分析及加速评测；加速运行器与纯分析分别位于独立模块 |
| [recovery/](recovery/) | 恢复锚点、重放失败场景，评估不同修复分支 |
| `runners/` | 原生 benchmark 评测、分支对照、显式事后复审和筛查服务编排 |
| `visualization.py` | 时间线、视频和关键帧输出 |

`records/` 和纯指标不调用模型、不启动仿真、不控制机器人，UI 只读取这一侧的证据。`runners/` 以及 `comparison/acceleration.py` 是主动运行实验的入口，需要显式调用。

普通和带状态跟踪的 RoboCasa 评测共用 `runners/robocasa_batch.py`，统一校验配置、设置回合种子、关闭环境并保存结果和视频。两种评测各自实现单回合采集，分别处理观测、动作和跟踪标签。

错误、超时或缺失评分不能算作已评分的任务失败；结果保留未知值。加速评测要求完整配对并同时报告成功率、执行状态和工作量，不以未完成的运行计算加速倍数。

失败诊断的模型输入使用 `context/assembly/diagnosis.py`，模型检测在 `detection/vlm.py`；将诊断转换为修复行动的流程在 `orchestration/recovery`。诊断输入与诊断后的行动分别归属 Context 和 Orchestration。

从项目根目录运行 `python -m robouse_rsi analysis status runs` 查看进度；离线分析命令和所需记录格式见下方指南。

[记录读取](records/README.md) · [加速评测](../../docs/inference-acceleration.md) · [记录格式](../runtime/RECORDING.md)
