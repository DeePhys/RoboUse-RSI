# LLM 运动规划与监督能力

这次功能合并以 OpenRSI v0.3 为基础，吸收 `user/daiws/V02_add_astra+spotter` 的关节/末端规划、模型接入、示范记忆及监督条件。第三方 benchmark、模型子模块与 Isaac Sim 5.1 环境方案保持原样。

## 职责划分

| 能力 | 实现位置 | 边界 |
|---|---|---|
| 观察 → 决策 → 执行循环 | `methods/workflows/motion_planning.py` | 可替换流程；不操作文件或启动仿真 |
| 关节目标、末端目标编译 | `components/agent/motion_planning/`、`components/actions/` | 校验工具参数；关节插值；规划路径重采样、双臂同步、到达后夹爪动作 |
| 对话与近期图像选择 | `components/memory/conversation.py`、`memory_out/recent_images.py` | 使用 MemoryUnit；生成模型视图时裁剪旧图像，原始记忆不变 |
| 图文示范 | `components/memory/memory_in/motion_demonstrations.py` | 读取显式配置的文字或 HDF5 示范；不读取历史运行 transcript |
| Chat / Responses / Codex | `integrations/providers/tool_*.py` | 请求、工具协议转换、重试、硬超时、多密钥轮换；加密 reasoning 留在 provider 会话状态 |
| 观测、限位、cuRobo 路径规划 | `integrations/benchmarks/motion/` | 读取公开传感器与机器人参数；调用原生规划器，不修改第三方源码 |
| 真实动作执行和记录 | `runtime/motion_planning/` | 共用 `core.types`、RoboDojo codec、ExperimentRecorder；以原生控制计数为准 |
| 监督条件 | `config/experiments/spotter_robodojo_*.yaml`、`config/supervision.py` | 筛查后判定、直接判定、关闭监督、少样本、历史窗口可独立设置 |
| 汇总和界面 | `analysis/supervision_compare.py`、既有 `ui/` | 读取统一实验记录；不再提供旧 transcript 查看器 |

`core.motion.MotionPlan` 表示待执行路径及规划信息，其动作元素仍是 `core.types.Action`。执行时转换成公共 `ActionChunk`，收到公共 `ExecutionReceipt`；不另设观测或动作格式。

关节模式将具名关节目标插值成控制序列。末端模式把目标抓取位姿转换为法兰目标，调用原生路径规划器，重采样与同步双臂路径后执行。它与已有逐步末端增量 + 局部 IK 是不同动作能力，可以分别选择。

## 快速试跑

先按主 README 准备 RoboDojo、资产和支持的仿真环境。工具模型 SDK 是可选依赖：

```bash
uv pip install --python .venv/bin/python -e '.[motion]'
```

HTTP 模型调用在仿真解释器的隔离子进程中执行，因此使用 HTTP 时也需在所选仿真环境安装 `openai==3.8.0`；使用 Codex 接入不需要该 SDK。

```bash
# 本机配置密钥；不要写进提交文件。
export L3_INSPECT_BASE_URL=https://api.openai.com/v1
export L3_INSPECT_API_KEY_ENV=OPENAI_API_KEY
export L3_INSPECT_REASONING_EFFORT=xhigh

python -m openrsi evaluate motion \
  --mode eef --data-root data/robodojo \
  --output runs/motion-check --max-steps 20 --dry-run
# 检查命令后去掉 --dry-run 执行。
```

`--sim-python` 默认采用统一 runtime 选择器；可显式指定独立 Python 3.11 / Isaac Sim 5.1 解释器。`--mode joint` 改为关节目标。默认 manifest 是少量布局冒烟配置；完整任务列表用 `--manifest` 指定。`config/launch/motion_joint.yaml` 和 `motion_eef.yaml` 可用于已有 YAML launcher。

Codex 配置：`L3_INSPECT_TRANSPORT=codex`；服务使用已有的 Codex 适配器。模型配置、图像窗口、任务提示等参考选项集中在 `config/motion_planning.py`，`L3_INSPECT_*` 是这些配置的环境变量名。已有 `run supervise --preset ...` 提供六组监督条件；RoboDojo YAML 是原方法在该 benchmark 的适配，不能等同于原 RoboCasa / RoboTwin 实验协议。

## 记忆、结果与训练数据

每轮请求保存模型实际获得的输入与输出，原始图片以附件关联。近期图像选择保留文本、工具调用和工具结果，省略早期普通观测的图片；示范和显式等待观察帧受保护。它与已有定间隔关键帧 / gap 采样是两种不同选择策略。

运行记录、实时 UI、ShareGPT 和 LeRobot 导出走 v0.3 的公共链路。规划不可达、参数修复和控制拒绝保留诊断；没有实际执行的动作不进入机器人训练样本。停止默认执行零步；`OPENRSI_MOTION_STOP_HOLD=1` 可显式选择参考实现的最后一步保持。

不保留 `l3_inspect_transcript.json` 的写入、读取、导入或导出，也不提供 `PRIOR_TRANSCRIPT` 回放。未来跨尝试记忆应通过 OpenRSI 的记忆协议实现。外部加密 reasoning 不作为普通文本经验或训练答案。

比较多个运行可创建 `{"runs": ["relative/run-a", "relative/run-b"]}`，然后：

```bash
python -m openrsi analysis supervision-compare --manifest compare.json
python -m openrsi analysis ui runs
```

## 来源与验证

迁入分支提交：`78316fad5fc3c479a7c22d4b8823872838dfbc9d`。RoboProbe 来源修订：`3c0bc68383a75bf3fa2d7bfc5ab1d1241c7e171e`。Spotter 来源修订：`e90090cbbd625d27f140b771cf72dfe0110b4a9d`。许可证、来源范围和修改记录见 [RoboProbe NOTICE](../licenses/RoboProbe-NOTICE.txt)、[Spotter NOTICE](../licenses/Spotter-NOTICE.txt) 和 [来源清单](../licenses/integration-sources.json)。原项目的版权头保留。

不随源码发布上游逐任务成绩和布局结果；`config/references/roboprobe/smoke.json` 仅为待执行任务配置。历史参考结果保留在 Git 历史。验证包括离线算法与协议回归，以及真实 RoboDojo / Isaac Sim 5.1 的关节、末端两种短控制链路。最初的短冒烟采用固定模型响应，各执行两个控制步。

2026-11-04 补充一条真实模型轨迹：`general_pickup`，seed 0 / layout 0，Codex `gpt-6-astra / xhigh`，末端规划、最近两轮图像。任务为将浅绿色剪刀抬高 10 cm，RoboDojo 判定成功，得分 1.0；16 次模型调用、86 个实际控制步、进程退出码 0。期间一次不可达目标返回模型修正，没有产生虚假的控制帧。16 条 ShareGPT 样本的答案与原始模型输出一致，LeRobot v3 的 86 行动作逐行对应执行记录，三路视频各 86 帧、25 FPS。UI 的共享数据集视频入口也已补齐。该轨迹验证末端规划闭环，不代表 Spotter 实机/仿真监督分支、所有模型接入或论文成功率已经完成实测。

工具反馈后紧接新观测时，原始日志保留独立的 `tool` / `user` 消息。ShareGPT 导出把这两个连续输入合为一个输入回合，并用 `[user]` 标出边界，以符合 LLaMA-Factory 的输入/输出交替要求；不会虚构中间的 assistant 回复。
