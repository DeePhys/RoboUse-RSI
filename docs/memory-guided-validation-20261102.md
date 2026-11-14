# 记忆驱动流程：早期简化验证记录

后续已使用指定 Pi0.5 / SAM3 和原生 SDK 跑通完整闭环，见 [最新验证报告](native-tool-validation-20261102.md)。以下保留早期不同权重和预算的诊断记录。

2026-11-02，本机通过 OpenRSI 自有 Agent、方法、服务与 benchmark 接口完成了一次“读取经验 → 定位 → LLM 委托 Pi0.5 → 真实评分 → 经验提炼 → 发布”的探索流程。**流程执行完成，抓取任务失败；不能据此宣称复现 RPent 的成功率。**

方法与边界见 [接入指南](memory-guided-exploration.md)。参考代码固定为 RPent `0e406bb96d670d0c18a4cea9a6ea047119661d19`，运行未导入 RPent。

## 实际运行

| 项目 | 本次值 |
| --- | --- |
| Benchmark | RoboDojo，`general_pickup`，seed 0 / layout 0 |
| 任务原文 | `Pick up the mint green scissors by 10 cm.` |
| 仿真 | 独立 Python 3.11 / Isaac Sim 5.1，ARX-X5 |
| 规划与提炼 | 本机 Codex structured provider，`gpt-6-astra`，`xhigh` |
| VLA | 本机 Pi0.5，`pi05_flash`，RoboDojo step50000 权重，预测 horizon 10 |
| 限制 | 环境最多 100 控制步；本次规划最多 4 个决策/工具调用 |
| 初始经验 | 新建本地库，索引声明尚无已发布经验 |
| 实际动作 | 8 个预测 chunk，合计 80 个物理控制步 |
| 原生结果 | `success: false`，`episode_score: 0.0` |
| 结束原因 | Agent 决策预算耗尽；本条没有后续物理恢复动作 |
| 提炼与发布 | 1 条全局失败经验；未发布成功任务 audit/recipe |

实际配置（本地历史产物：`runs/memory-guided-robodojo-20261102/explore.yaml`）与公共示例不同：本次将决策预算压到 4 次，用来检查完整流程；公共示例默认允许 12 次。它们都不是官方完整评测配置。

## 工具调用顺序

| 次数 | 调用 | 反馈与物理步数 |
| --- | --- | --- |
| 1 | `read_text_file("memory/MEMORY.md")` | 读取初始索引；0 步 |
| 2 | `view_env_state(step=-1)` | 当前三路相机和机器人状态；0 步 |
| 3 | `back_project(row=321, col=441, camera="cam_right_wrist")` | 深度 `0.2875 m`，世界坐标 `[0.388, -0.0478, 0.7779]`；0 步 |
| 4 | `pi0_pick(prompt=..., max_chunks=8)` | 调用 Pi0.5，执行 80 步；未检测到抓取 |

第 4 次调用的实际子指令：

```text
Use the right gripper to grasp the mint green scissors immediately right of the baseball, gripping the solid handle neck near the metal pivot. Lift the scissors vertically by 10 cm and hold them securely. Keep the left arm clear and avoid disturbing other objects.
```

抓取反馈：

```json
{
  "status": "completed",
  "executed_steps": 80,
  "chunks_used": 8,
  "stop_reason": "step_budget",
  "success": false,
  "grasp_detected": false,
  "matched_arm": null
}
```

这里 `completed` 只表示工具按约定返回。左末端起始高度约 `0.9215 m`、峰值 `1.0747 m`，右末端基本未移动；这些状态不能证明指定目标被右手抓起。原生评分和抓取检测均没有给出成功。

子执行轨迹共有 88 条记录：8 条预测事件与 80 条动作回执。实际物理步数为 80。该运行产物中的旧字段 `trace_steps` 计的是记录条数，后续源码已将其更名为 `trace_entries`，避免混淆；`executed_steps` 始终是实际步数。

## 经验产物与复用验证

模型提炼并发布了：

verify_pickup_from_grasp_and_target_motion.md（本地历史产物：`runs/memory-guided-robodojo-20261102/corpus/global/verify_pickup_from_grasp_and_target_motion.md`）

这条经验记录“末端升高不能单独证明抓取成功”，引用本轮 cell，confidence 为 `single-shot`。文档保留了局限：没有动作后的目标深度测量，不能确定机械失败原因，也不能把建议的恢复办法描述为已验证有效。

发布报告（本地历史产物：`runs/memory-guided-robodojo-20261102/exploration/agent/general_pickup_l0_s0_a0/publication.json`）中 `task: false`，成功动作配方未进入任务记忆库。发布后的库指纹：

```text
06e4ae70095a0c45a732d9407c0efc61551b438b6edb9db1f3be0985795ec507
```

随后启动了新的 RoboDojo 环境进行只读复用。首个 LLM 请求收到 `429 Too Many Requests`，因此 **LLM 实际检索新经验这一项尚未通过**，也没有执行新动作。

另行使用同一个注册工具接口读取真实索引和上述经验叶文档，两个读取都成功，哈希一致；写入已发布文档被拒绝，库的前后指纹相同。这是工具层回读验证，不是另一次成功的 LLM 轨迹：本地回读结果（本地历史产物：`runs/memory-guided-robodojo-20261102/tool-readback/result.json`）。

## 本地记录与视频

这些路径是本机运行产物，未将模型权重或大附件提交进仓库。

| 内容 | 路径 |
| --- | --- |
| 探索总结果 | agent/result.json（本地历史产物：`runs/memory-guided-robodojo-20261102/exploration/agent/result.json`） |
| 四次实际模型输入输出 | general_pickup_l0_s0_a0/（本地历史产物：`runs/memory-guided-robodojo-20261102/exploration/agent/general_pickup_l0_s0_a0`） 下 `decision-0001` 至 `decision-0004` |
| 反思输入、输出与模型用量 | 同目录 `reflection/` |
| 原生结果与发布报告 | 同目录 `result.json`、`publication.json` |
| 记忆、观测与物理动作 | 同目录 `memory.json`、`observations.json`、`trace-*.json`、`arrays/` |
| 三相机视频 | trajectory.mp4（本地历史产物：`runs/memory-guided-robodojo-20261102/exploration/agent/trajectory.mp4`） |
| 只读评测限流日志 | readback.log（本地历史产物：`runs/memory-guided-robodojo-20261102/readback.log`） |

视频由真实 80 步的观测图像生成，以 10 fps 展示，不表示仿真实际耗时或模型推理速度。

## 代码检查及已修复问题

全套 **336 项测试、6 项子测试通过**；Ruff 检查通过；wheel 构建成功，并确认包含新配置、参考 manifest 和第三方许可证。

行为测试覆盖文件访问边界、只读约束、证据合并与冲突、成功配方发布、跨两轮服务/记忆复用、VLA chunk 中途停止、冻结计划重新定位、严格 JSON schema 的可选参数、图像无损去重与发布后的资源引用。记忆证据合并和标定投影还有固定上游函数生成的数值对照数据。

实跑过程中修复了：未注册 reward predicates 时空条件错误地给出成功、把初始化的 `success` 状态当作任务结果、RGB-only 配置导致缺深度、策略动作后使用旧深度帧、Codex strict schema 可选字段不兼容、切换工作目录后找不到资源、解析解释器符号链接而丢失 venv，以及图像数组展开造成巨型 JSON 日志。

早期诊断保存在 `startup-failures/` 和 `diagnostic-rgb-only/`；其中存在错误的 0 步成功记录，已与有效语料隔离，**不计入有效结果，也未用于本次经验提炼**。RGB-only 诊断执行过 80 步，但被模型限流打断；有效探索结果是本报告引用的 `exploration/`。

本次未验证 SAM3 真模型、冻结计划的真实重放、其他 benchmark 的该方法轨迹、官方经验/提示/预算的配对评测，或原生 SDK 会话及压缩策略的等价性。接入实现和效果复现仍须分别验收。
