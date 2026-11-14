# 参考模型与完整流程验证

2026-11-02，OpenRSI 在 RoboDojo 上完成了 **原生 LLM 工具会话 → SAM3 定位 → Pi0.5 抓取 → 原生评分 → 经验提炼与发布 → 新会话读取经验 → 冻结计划 → 无 LLM 重放**。三次有效抓取运行都成功，均执行 68 步。

这是同一 `general_pickup / seed 0 / layout 0` 的流程验收，不是三个独立评测样本，也不证明记忆提高了成功率。原始任务为：

```text
Pick up the mint green scissors by 10 cm.
```

[安装与运行](native-tool-setup.md) · [架构与扩展点](memory-guided-exploration.md) · [参考来源清单](../openrsi/config/references/rpent.json)

## 使用的模型和环境

| 项目 | 实际配置 |
| --- | --- |
| 参考代码 | RPent `0e406bb96d670d0c18a4cea9a6ea047119661d19`；运行不导入 RPent |
| LLM | `gpt-6-astra / medium`，`openai-codex 0.163.0` 原生持久会话，经本地 MCP 调用工具 |
| VLA | 指定 RoboDojo Pi0.5 `59999`，3.35B；horizon 50、去噪 5 步、RLinf/OpenPI 混合精度推理 |
| 视觉定位 | `facebook/sam3` 真模型；掩码中心点取整后读取深度并反投影 |
| 仿真 | Isaac Sim 5.1 / Python 3.11，参考 `robodojo_runtime` steppable bridge，1000 次放置稳定步 |
| 经验提炼 | 独立 `codex_structured` 角色，`gpt-6-astra / medium` |
| 模型下载 | Pi0.5 经 Hugging Face 镜像、SAM3 经 ModelScope，大权重下载显式不使用环境代理 |
| 设备 | RTX 4090 24GB；仿真与两个模型隔离进程、共享 GPU |

下载长度和实际 SHA256 在本机 assets-receipt.json（本地历史产物：`runs/rpent-parity-20261102/assets-receipt.json`），转换日志为 conversion.log（本地历史产物：`runs/rpent-parity-20261102/conversion.log`）。模型源码、checkpoint revision 和依赖版本均有固定清单。

### 必须修正的 checkpoint 接口差异

参考 RLinf RoboDojo 适配将状态和动作按“两臂关节在前、两个夹爪在后”排列，但 `59999` 的训练配置与归一化统计采用“左臂、左夹爪、右臂、右夹爪”。未经修正时，夹爪值会落入右臂关节，增量动作也加错维度。

OpenRSI 设置 `checkpoint_layout: interleaved`，只修正适配边界的排列与 Delta/AbsoluteActions mask，不修改模型权重。字面上游排列仍可通过 `grouped` 选择，作为诊断对照。首条 `bottles-native-1` 使用了错误排列，已标记为接口诊断，不能用来评价 RPent 方法效果。

## 三次实际运行

| 运行 | LLM 工具调用 | 物理步数 | 原生评分 | 证据 |
| --- | ---: | ---: | --- | --- |
| 探索与发布 | 6 | 68 | success，1.0 | result.json（本地历史产物：`runs/rpent-parity-20261102/pickup-explore-2/agent/general_pickup_l0_s0_a0/result.json`） |
| 新会话只读复用 | 9 | 68 | success，1.0 | result.json（本地历史产物：`runs/rpent-parity-20261102/pickup-readback/agent/result.json`） |
| 冻结计划重放 | 0；执行器调用 3 个工具 | 68 | success，1.0 | result.json（本地历史产物：`runs/rpent-parity-20261102/pickup-replay/agent/result.json`） |

首次探索的实际顺序：

```text
view_env_state()
list_dir(path="memory/")
read_text_file(path="memory/MEMORY.md")
segment(camera="cam_head", text_prompt="mint green scissors")
back_project(camera="cam_head", row=209, col=492)
pi0_pick()
```

`pi0_pick()` 使用环境原始指令，不额外改写；默认预算 8 个 chunk，实际在第二个 chunk 的第 18 步由任务成功终止，剩余动作不再执行。

工具回执中的 `grasp_detected=false` 与 benchmark `success=true` 同时保留：该抓取没有满足“先下降至少 6cm 再抬升”的启发式，任务却已经完成。不能把启发式当成评分器，也不能把 `interrupted` 一律解释为失败。本次最终图像可见剪刀在右夹爪中。

### 经验发布与读取

外层提炼生成一条全局经验，并发布成功任务的 audit 与 MemoryUnit recipe。发布报告：publication.json（本地历史产物：`runs/rpent-parity-20261102/pickup-explore-2/agent/general_pickup_l0_s0_a0/publication.json`）。经验重点是：任务终止时，工具局部抓取标志不应覆盖外部 benchmark 的最终裁决。它仅有一次证据，不宣称跨任务规律。

新的 LLM 会话实际读取了：

```text
memory/MEMORY.md
memory/global/terminal-verdict-over-pick-diagnostics.md
memory/task-specific/general_pickup_l0_s0_a0.json
```

读取路径、内容哈希和评测前后快照均在 experience.json（本地历史产物：`runs/rpent-parity-20261102/pickup-readback/agent/experience.json`）。库指纹前后相同：

```text
085b0d6f38a7e624fb9bef2da85dcfa40b4bb1a1c429731a9e5ca6664038ea70
```

因此这次验证了 **LLM 实际读到新发布的经验**，而不只是文件工具可读。

### 冻结计划与无 LLM 重放

实际冻结计划（本地历史产物：`runs/rpent-parity-20261102/pickup-plan.json`） 的完整内容：

```json
{
  "version": 2,
  "task": "general_pickup",
  "anchors": {
    "mint green scissors": {
      "query": "mint green scissors",
      "method": "sam3_mask_centroid_floor_v1",
      "refine_camera": null,
      "min_score": 0.2
    }
  },
  "actions": [
    {
      "action": "pi0_pick",
      "arguments": {},
      "anchor": "mint green scissors",
      "offset": null
    }
  ]
}
```

重放创建新的仿真，先重新分割、重新取深度，再调用 Pi0.5；没有启动 native planner，没有 LLM 请求。该例只冻结了抓取委托，因此验证的是分割预检与 VLA 重放。**带偏移的 `move_to`、腕相机复核和抓取重试分支仍由单元/数值对照测试覆盖，本例没有触发这些分支。**

导出器保留“每个动作之前必须有新鲜分割和中心点深度”的限制。只对最后一次因真实 benchmark 成功而截断的动作允许导出；取消、失败、控制器中断仍拒绝导出。

## 视频与原始记录

视频均来自真实观测，包含初始状态和 68 个动作后的状态；10 fps 是播放速度，不代表仿真或推理耗时。附件保存在本地 `runs/`，不把权重、图片和视频加入 Git。

| 内容 | 本机文件 |
| --- | --- |
| 探索视频 | trajectory.mp4（本地历史产物：`runs/rpent-parity-20261102/pickup-explore-2/agent/general_pickup_l0_s0_a0/trajectory.mp4`） |
| 读取经验后的轨迹 | trajectory.mp4（本地历史产物：`runs/rpent-parity-20261102/pickup-readback/agent/trajectory.mp4`） |
| 无 LLM 重放视频 | trajectory.mp4（本地历史产物：`runs/rpent-parity-20261102/pickup-replay/agent/trajectory.mp4`） |
| 重放最终三视角 | final-frame.png（本地历史产物：`runs/rpent-parity-20261102/pickup-replay/agent/final-frame.png`） |
| 原生模型输入、工具回执与用量 | 各 LLM 运行的 `agent/native-session/`；探索运行位于对应 attempt 目录下 |
| 完整动作与观测 | 每轮 `memory.json`、`observations.json`、`trace-*.json`、`arrays/` |

## 验收范围

RoboDojo 本地的上述闭环已完成；RPent 官方 RoboDojo 入口目前本身是实验性单次评测接口，将外层探索用于该 benchmark 是 OpenRSI 扩展。参考没有可直接对齐的 RoboDojo 全套官方成功率。

原生会话已使用官方 Codex SDK；本轮短轨迹没有触发 SDK 自动压缩。Claude/API 的原生持续会话、其他 benchmark 的完整方法评测、官方经验库与多种子结果仍未在本次验证，不能宣称已经完整复现全部论文数值结果。

早期基础设施失败与错误排列运行保留为诊断记录：`pickup-explore-1` 的 SDK 启动失败没有执行动作；`bottles-native-1` 的错误排列也没有进入此次经验库。仿真关闭曾被 IsaacLab 的停止回调阻塞，现已在资源所有者关闭前解除回调；上述三次运行均正常退出。

## 补充任务与代码检查

使用修正后的同一模型配置，额外运行了 `put_bottles_into_dustbin / layout 0`。LLM 先对粉色瓶子发出 12 个 chunk 的委托（600 步），再使用原始指令继续；最终达到 700 步上限，原生 `success=false / score=0.0`。它没有触发 `move_to / place_in_bin`，因此不能用这条轨迹证明混合控制分支或多物体任务成功：实际结果（本地历史产物：`runs/rpent-parity-20261102/bottles-native-2/agent/result.json`）。这条是有效负结果，与前面的错误排列诊断分开记录。

代码验证共 348 项测试和 6 项子测试通过（全套 344 项，另加 4 项下载边界测试），Ruff 通过，wheel 构建成功并确认包含新增模型、原生会话、实验配置和下载 manifest。新增回归覆盖状态/动作夹爪排列、终止回执交付、成功终止动作的冻结条件、无代理断点下载、Range 忽略时重启和内容校验。依赖的完整解析记录在 `environment/reference-policy-resolved.txt`。


另做了两条明确加入接口检查指令的轨迹，不与参考提示下的三条主验收混算：

| 检查 | 实际回执 | 后续任务结果 |
| --- | --- | --- |
| 保持当前位姿、闭合右夹爪、交给 Pi0.5 | `move_to` 因已经到位执行 0 步；`set_gripper(+1)` 执行 1 步并返回 closed | 66 步成功；只验证路由和夹爪交接，不验证 IK 移动 |
| 右手上移 3cm、开夹爪、交给 Pi0.5 | IK 实际执行 1 步，目标误差 3.1mm；`set_gripper(-1)` 执行 1 步并返回 open | 达到 200 步上限失败；接口调用通过，不能宣称改变起始位姿后的策略效果已复现 |

第二条的目标 z 为 `0.9515000`，实测 z 为 `0.9483724`，`reached=true`，`ik_error=null`。原始结果分别在 primitive-handoff（本地历史产物：`runs/rpent-parity-20261102/primitive-handoff/agent/result.json`） 和 ik-handoff（本地历史产物：`runs/rpent-parity-20261102/ik-handoff/agent/result.json`）。所有验收与补充任务的机器可读汇总见 validation.json（本地历史产物：`runs/rpent-parity-20261102/validation.json`）。
