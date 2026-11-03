# 时间采样记忆：RoboDojo 实测案例

本文保存目录分层重构前采集的真实数据。当前实现见 [Memory 指南](../../../openrsi/components/memory/README.md)；本文的模型输入、动作、回执和运行参数保留当时原值。

本案例来自 **2026-11-02 使用 OpenRSI 运行的 RoboDojo `align_blocks` 短轨迹**。对比真实发送的第 3、4 轮请求，展示时间采样记忆如何保留历史，以及同一段交互如何被省略区间摘要（GAP）替代；没有离线改写采样参数来模拟 GAP。

**时间采样记忆**按固定时间间隔选择完整的历史交互，并保留最新交互。代码中的 `anchor` 表示时间采样点（锚点）；`GAP` 表示被省略区间的标记与摘要。与之对应，**完整历史记忆（full）**保留全部已记录交互。

| 设置 | 实际值 |
| --- | --- |
| 模型 / 服务 / 推理等级 | `gpt-6-astra` / Codex / `xhigh` |
| 任务 | `align_blocks`，seed=0，layout=0，zero-shot |
| 控制方式 | `ee_delta`，每行 14 个数，每轮预测 10 步、最多执行 10 步，25 Hz |
| 记忆 | 时间采样记忆，配置值 `anchored`，`capacity=8`，`maximum=200`，`retain_latest=true` |
| 时间采样点（锚点） | `[0,25,50,75,100,125,150]`；另预留一个最新片段名额 |
| GAP 前请求 | 第 3 轮，第 20 步，3 张观测图 |
| 首次含 GAP 请求 | 第 4 轮，第 30 步，4 张观测图 |
| 停止位置 | 取得第 4 轮响应后主动停止；最后记录的观测为第 31 步 |

这次测试验证真实模型请求中的记忆选择与拼接，未完成任务，因此没有任务成功结论。第 4 轮输出的 10 步动作是预测计划，不能称为已完整执行。

## 阅读约定

本页保留两轮请求中的所有文本字段、机器人状态数值、完整的 10×14 动作数组、执行回执、GAP 和模型输出，不缩写重复动作，不舍入数值。请求阅读视图仅做两项显示转换：

- 图片 `data URI` 换成 `image-001.jpg` 等文件名；这些名称表示图片附件，仓库不附图片、不嵌入 base64，也不创建失效图片链接。
- 将 `arguments`、`output`、观测及标定 `text` 中可解析的 JSON 字符串展开为对象，便于阅读。实际接口里这些字段仍是字符串；下文另保留原样的 Codex 提示文本。

`request` 是 OpenRSI 交给 provider 的结构化请求。Codex provider 将它转换为提示文本及按 `attachment_index` 排列的图片，返回动作 JSON，再由适配器封装成 `function_call`。下面分别展示这两种形式。

## 输入、存储与输出

```text
模型返回 act(actions, execution_note)
  → 控制器执行并返回回执 + 新观测
  → 输入协议记录 MemoryUnit：前后观测引用、proposal、feedback、execution
  → memory 存储完整交互
  → 时间采样选择完整片段，为被省略的区间生成 GAP 标记与摘要
  → 输出协议与 context 拼接下一轮请求
  → Codex provider 转成提示文本与图片附件
```

0–10、10–20、20–30 分别是一段上层交互，每段包含 10 个控制步。采样只改变下一轮可见的上下文，不从本地存储或运行存档删除原始动作。运行时沿用进程内记忆，不需要每轮重新读取历史请求文件。

## 两轮的时间采样结果

| 交互区间 | 第 20 步请求 | 第 30 步请求 |
| --- | --- | --- |
| 0–10 | 命中锚点 0，完整保留 | 命中锚点 0，完整保留 |
| 10–20 | 最新片段，完整保留 | 不命中锚点且不再最新，替换为 GAP `[10,20)` |
| 20–30 | 尚未发生 | 命中锚点 25，且为最新片段，完整保留一次 |

时间采样点（`anchor`）选择的是满足 `start < anchor <= end` 的整个片段；锚点 0 特别保留首段。锚点 25 不要求环境额外采集第 25 步图片，也不会把 20–30 拆成两段。固定锚点与最新片段命中同一段时去重。

### 实际消息顺序

`instructions` 与 `tools` 位于请求顶层；下表是 `input` 中逐项的顺序。每个“观测”消息包含机器人状态、图片及 `OBSERVATION_END` 标记。

| input 索引 | 第 20 步请求 | 第 30 步请求 |
| --- | --- | --- |
| 0 | 任务指令 | 任务指令 |
| 1 | 相机标定 | 相机标定 |
| 2 | 观测 0 + `image-001.jpg` | 观测 0 + `image-001.jpg` |
| 3 | `act`：0–10 | `act`：0–10 |
| 4 | 0–10 执行回执 | 0–10 执行回执 |
| 5 | 观测 10 + `image-002.jpg` | 观测 10 + `image-002.jpg` |
| 6 | `act`：10–20 | `TRAJECTORY_GAP`：`[10,20)` |
| 7 | 10–20 执行回执 | 观测 20 + `image-003.jpg` |
| 8 | 观测 20 + `image-003.jpg` | `act`：20–30 |
| 9 | 无 | 20–30 执行回执 |
| 10 | 无 | 观测 30 + `image-004.jpg` |

第 30 步的图片更多，是因为轨迹增加了新观测。GAP 前后的第 10、20 步观测均保留。本例每 10 步采一次观测，10–20 内原本没有额外的中间观测；这次 GAP 实际移除的是该段完整动作参数和执行回执，而不是每隔 10 步重复插入一个无作用的标记。

### 被替换的完整交互

以下两条消息来自第 20 步请求的 `input[6:8]`。第 30 步请求不再携带这两条消息，而用下一节的 GAP 替代。

```json
[
  {
    "type": "function_call",
    "name": "act",
    "call_id": "act-529a4225541d421e9414d74795f6bca9",
    "arguments": {
      "actions": [
        [0, 0.005, 0, -0.04, 0.04, -0.04, 1, 0, 0, 0, 0, 0, 0, 1],
        [0, 0.005, 0, -0.04, 0.04, -0.04, 1, 0, 0, 0, 0, 0, 0, 1],
        [0, 0.005, 0, -0.04, 0.04, -0.04, 1, 0, 0, 0, 0, 0, 0, 1],
        [0, 0.005, 0, -0.04, 0.04, -0.04, 1, 0, 0, 0, 0, 0, 0, 1],
        [0, 0.005, 0, -0.04, 0.04, -0.04, 1, 0, 0, 0, 0, 0, 0, 1],
        [0, 0.005, 0, -0.04, 0.04, -0.04, 1, 0, 0, 0, 0, 0, 0, 1],
        [0, 0.005, 0, -0.04, 0.04, -0.04, 1, 0, 0, 0, 0, 0, 0, 1],
        [0, 0.005, 0, -0.04, 0.04, -0.04, 1, 0, 0, 0, 0, 0, 0, 1],
        [0, 0.005, 0, -0.04, 0.04, -0.04, 1, 0, 0, 0, 0, 0, 0, 1],
        [0, 0.005, 0, -0.04, 0.04, -0.04, 1, 0, 0, 0, 0, 0, 0, 1]
      ],
      "execution_note": "Advance the open left gripper toward the set square’s left end while continuing its downward orientation at the current EE height. Keep the right arm stationary; grasp clearance remains uncertain."
    }
  },
  {
    "type": "function_call_output",
    "call_id": "act-529a4225541d421e9414d74795f6bca9",
    "output": {
      "executed_step_interval": [10, 20],
      "predicted_steps": 10,
      "dispatched_steps": 10,
      "executed_steps": 10,
      "unexecuted_steps": 0,
      "executed_prediction_indices_inclusive": [0, 9],
      "executed_command_ledger_sha256": "820db6cef74bfacbaed17b6279f7e8f0e10363c5d4c26e3c00704267469d2b89",
      "last_submitted_command": {
        "left_ee_pose": [-0.28476595878601074, -0.2726849317550659, 0.9412476420402527, 0.8053427338600159, -3.920740709872916e-06, 0.5184870362281799, 0.28739234805107117],
        "left_ee_joint_state": [1.0],
        "right_ee_pose": [0.30044272541999817, -0.35229969024658203, 0.9214999675750732, 0.706893265247345, -1.4518835200760805e-07, 1.0947035633535052e-07, 0.7073202133178711],
        "right_ee_joint_state": [1.0]
      },
      "latest_tracking": {
        "left": {
          "position_error_m": 0.000624797131204351,
          "orientation_error_rad": 0.010173359155984038
        },
        "right": {
          "position_error_m": 2.819320175084436e-05,
          "orientation_error_rad": 0.0003013499951376096
        }
      },
      "controller_events": [],
      "sampled_steps": [20],
      "terminal": false,
      "success": "not supplied to policy; infer progress from RGB only"
    }
  }
]
```

### 实际省略区间与摘要（GAP）

GAP 是一条 `role=user` 消息里的 `input_text`，文本以 `<TRAJECTORY_GAP>` 开头、以 `</TRAJECTORY_GAP>` 结束。标签内的完整内容如下：

```json
{
  "source": "LIVE",
  "reason": "compressed_history",
  "omitted_action_interval": [10, 20],
  "interval_convention": "[start,end)",
  "notice": "Intermediate actions and observations are not shown. Do not infer continuity or task success across this gap.",
  "summary": {
    "chunks": [
      {
        "action_interval": [10, 20],
        "execution": {
          "executed_steps": 10,
          "predicted_steps": 10,
          "discarded_prediction_steps": 0,
          "execution_note": "Advance the open left gripper toward the set square’s left end while continuing its downward orientation at the current EE height. Keep the right arm stationary; grasp clearance remains uncertain.",
          "controller_interrupted": false
        }
      }
    ]
  },
  "summary_scope": "Reported action intent or execution metadata; not verified visual outcome or task success."
}
```

保留的是区间、已执行/预测/丢弃步数、原有意图说明和中断标记；不保留原始动作数组、最后提交目标、详细跟踪误差或完整回执。`execution_note` 是模型声称的意图，不是抓取成功的证据。GAP 的通用提示提到省略动作和观测，但本次这个区间没有额外中间观测可供省略。

### 图片附件对应关系

| 文件名（仅标记图片） | 观测步数 | 第 20 步请求 | 第 30 步请求 |
| --- | --- | --- | --- |
| `image-001.jpg` | 0 | attachment 1 | attachment 1 |
| `image-002.jpg` | 10 | attachment 2 | attachment 2 |
| `image-003.jpg` | 20 | attachment 3，当前观测 | attachment 3，历史观测 |
| `image-004.jpg` | 30 | 无 | attachment 4，当前观测 |

原图均为 1920×480 的左腕、头部、右腕三视图拼图。本页仅保留名称和关联关系，不能凭这些名称判断机器人是否成功抓取。

## 第 20 步的完整输入与输出

<details>
<summary>完整结构化请求（阅读视图）</summary>

```json
{
  "model": "gpt-6-astra",
  "instructions": "Control dual ARX X5 from RGB, task instruction and proprioception using exactly one act call per turn. Reason internally; execution_note is a brief intent/uncertainty note. Do not access simulator object poses, rewards, task code or layouts.\n\nEE means link6, not fingertip/TCP. EE poses use environment-origin positions with world-aligned axes, meters, and quaternions [w,x,y,z]. Use the left arm in the robot's left workspace and the right arm in its right workspace. Do not cross the arms. Keep both arms in the selected elbow-up configuration and avoid downward elbow folding. Maintain configuration continuity throughout motion and leave a margin from full arm extension. Grippers use normalized opening targets: 0 fully closed, 1 fully open; keep 0 while holding. This is position control, not a force command. Reported gripper state is the previous command, not measured aperture or grasp success; judge retention from RGB.\n\nEach action row has 14 numbers: [left6,left_gripper,right6,right_gripper]. Use at most six decimal places. action_space=ee_delta: each arm6=[dx,dy,dz,rx,ry,rz], world translation in meters and world rotation-vector increments in radians, not Euler angles. Start from the latest observed EE pose; within a chunk accumulate from the previous requested target: p_next=p_previous+dxyz, q_next=exp(rotvec)*q_previous. Per step, translation norm <= 0.03m and rotation norm <= 0.15rad. Predict exactly 10 steps per act; execute at most 10. Commands run at 25Hz. After a tracking-guard interruption, replan from the latest observation. Tool receipts identify executed steps and discarded suffixes; rejected acts execute zero steps. Small tracking residuals do not prove grasping or completion. Tool images show the current observation after the executed prefix. Continue until the environment ends the episode.\n\nTRAIN examples are separate trajectories. Learn progression and action scale, then adapt to current RGB; do not blindly replay coordinates or assume matching object layouts. Plans are not evidence of execution or success.\n\nRetained LIVE chunks show a starting observation, an action call, an execution receipt, and the immediate ending observation. <TRAJECTORY_GAP> marks omitted history, not a continuous displayed transition. Summaries describe recorded execution and stated intent, not proof of task success. execution_note is retained verbatim as stated intent when a LIVE chunk is compressed. OBSERVATION_END closes the displayed camera views only; it never means the episode ended. Use the latest LIVE observation for current geometry.\n\nBefore each LIVE EE action, the controller rejects IK solutions with a joint change greater than 0.15 rad from the observed joints or the preceding accepted IK target. A rejected action moves neither arm nor gripper; the remaining chunk is discarded. Use the receipt to distinguish the executed prefix from rejected actions, and replan with smaller increments or another approach.\n\nImages are native 1920x480 triptychs: left wrist | head | right wrist, each 640x480. Head pixels map as uv_triptych = uv_head + [640,0].\n\nHead calibration is fixed per episode. TRAIN and TEST_RUNTIME matrices are separate; a TRAIN call-id prefix identifies its episode when calibrations differ. K=intrinsic_matrix for the supplied head tile after resizing, before layout offset. T=camera_to_environment maps USD camera axes (+X right,+Y up,-Z forward) to the EE environment frame in meters. Project p: u=inverse(T)@[p,1], v=[u.x,-u.y,-u.z], h=K@v, uv_head=h.xy/h.z for v.z>0. Pixels use continuous top-left coordinates; resizing scales them without a pixel-center correction. Head only; not wrist-camera calibration.",
  "tools": [
    {
      "type": "function",
      "name": "act",
      "strict": true,
      "description": "Submit predicted action tensor [T,14]. Receive actual executed range and current RGB views.",
      "parameters": {
        "type": "object",
        "additionalProperties": false,
        "properties": {
          "actions": {
            "type": "array",
            "minItems": 10,
            "maxItems": 10,
            "items": {
              "type": "array",
              "minItems": 14,
              "maxItems": 14,
              "items": {
                "type": "number"
              }
            }
          },
          "execution_note": {
            "type": "string",
            "maxLength": 400
          }
        },
        "required": ["actions", "execution_note"]
      }
    }
  ],
  "input": [
    {
      "role": "user",
      "content": [
        {
          "type": "input_text",
          "text": "TASK:\nUse the set square to push the three blocks into a straight, aligned row, then reset the robot arm.\n\nOFFICIAL DESCRIPTION:\nThere is a set square and three blocks. The robot needs to use the set square to push the blocks until they are aligned in parallel in a straight row.\n\nOFFICIAL SCORING:\n- Score 0: The alignment, reset, or no-lift condition is not satisfied.\n- Score 100: The three cubes are in one straight aligned row, the robot returns to origin, and no cube has been lifted above the allowed height during the episode."
        }
      ]
    },
    {
      "role": "user",
      "content": [
        {
          "type": "input_text",
          "text": {
            "head_camera_calibration": {
              "source": "TEST_RUNTIME",
              "camera": "cam_head",
              "reference_step": 0,
              "intrinsic_matrix": [
                [288.1325378417969, 0.0, 320.0],
                [0.0, 336.4643249511719, 240.0],
                [0.0, 0.0, 1.0]
              ],
              "camera_to_environment": [
                [0.9999999999999999, 0.0, 0.0, 0.0],
                [0.0, 0.8660253441153968, -0.5000001033497976, -0.4099999964237213],
                [0.0, 0.5000001033497976, 0.8660253441153968, 1.3079999685287476],
                [0.0, 0.0, 0.0, 1.0]
              ]
            }
          }
        }
      ]
    },
    {
      "role": "user",
      "content": [
        {
          "type": "input_text",
          "text": {
            "observation_step": 0,
            "robot_state": {
              "left_arm_joint_state": [5.115578100012286e-13, -1.156115904982105e-15, 1.767066072491508e-17, 7.853062682560905e-16, -9.987136985467604e-13, 2.5006576670483227e-12],
              "left_ee_joint_state": [1.0],
              "left_ee_pose": [-0.2995290756225586, -0.35229986906051636, 0.921500027179718, 0.7069999575614929, -4.327419134142474e-08, -6.000607299938565e-08, 0.7072135210037231],
              "right_arm_joint_state": [5.115569426394906e-13, -1.1561103992679478e-15, 1.7667572032507807e-17, 7.853009213606109e-16, -9.98713048025457e-13, 2.5006572333674537e-12],
              "right_ee_joint_state": [1.0],
              "right_ee_pose": [0.3004709482192993, -0.35229986906051636, 0.921500027179718, 0.7069999575614929, -4.327419134142474e-08, -6.000607299938565e-08, 0.7072135210037231]
            }
          }
        },
        {
          "type": "input_image",
          "image_url": "image-001.jpg",
          "detail": "original"
        },
        {
          "type": "input_text",
          "text": "<OBSERVATION_END step=\"0\"/>"
        }
      ]
    },
    {
      "type": "function_call",
      "name": "act",
      "call_id": "act-b1056c04ce714cda83e6bfecd24d223a",
      "arguments": {
        "actions": [
          [0.0015, 0.003, 0.002, -0.04, 0.04, -0.04, 1, 0, 0, 0, 0, 0, 0, 1],
          [0.0015, 0.003, 0.002, -0.04, 0.04, -0.04, 1, 0, 0, 0, 0, 0, 0, 1],
          [0.0015, 0.003, 0.002, -0.04, 0.04, -0.04, 1, 0, 0, 0, 0, 0, 0, 1],
          [0.0015, 0.003, 0.002, -0.04, 0.04, -0.04, 1, 0, 0, 0, 0, 0, 0, 1],
          [0.0015, 0.003, 0.002, -0.04, 0.04, -0.04, 1, 0, 0, 0, 0, 0, 0, 1],
          [0.0015, 0.003, 0.002, -0.04, 0.04, -0.04, 1, 0, 0, 0, 0, 0, 0, 1],
          [0.0015, 0.003, 0.002, -0.04, 0.04, -0.04, 1, 0, 0, 0, 0, 0, 0, 1],
          [0.0015, 0.003, 0.002, -0.04, 0.04, -0.04, 1, 0, 0, 0, 0, 0, 0, 1],
          [0.0015, 0.003, 0.002, -0.04, 0.04, -0.04, 1, 0, 0, 0, 0, 0, 0, 1],
          [0.0015, 0.003, 0.002, -0.04, 0.04, -0.04, 1, 0, 0, 0, 0, 0, 0, 1]
        ],
        "execution_note": "Begin approaching the set square’s left end with the left gripper open, gradually orienting downward above the table. Keep the right arm stationary; grasp clearance remains uncertain."
      }
    },
    {
      "type": "function_call_output",
      "call_id": "act-b1056c04ce714cda83e6bfecd24d223a",
      "output": {
        "executed_step_interval": [0, 10],
        "predicted_steps": 10,
        "dispatched_steps": 10,
        "executed_steps": 10,
        "unexecuted_steps": 0,
        "executed_prediction_indices_inclusive": [0, 9],
        "executed_command_ledger_sha256": "9ab7fa1b878dba307cc0abb126f53866d6408205c78089b560155d76abca93b4",
        "last_submitted_command": {
          "left_ee_pose": [-0.2845289707183838, -0.3222999572753906, 0.9414997696876526, 0.8036333322525024, 4.18071067542769e-05, 0.27721962332725525, 0.5266144871711731],
          "left_ee_joint_state": [1.0],
          "right_ee_pose": [0.3004709482192993, -0.35229986906051636, 0.921500027179718, 0.7070000171661377, -4.327419489413842e-08, -6.000608010481301e-08, 0.7072135806083679],
          "right_ee_joint_state": [1.0]
        },
        "latest_tracking": {
          "left": {
            "position_error_m": 0.0005175908934946521,
            "orientation_error_rad": 0.009989872608381224
          },
          "right": {
            "position_error_m": 2.8223428699037218e-05,
            "orientation_error_rad": 0.00030177172405926236
          }
        },
        "controller_events": [],
        "sampled_steps": [10],
        "terminal": false,
        "success": "not supplied to policy; infer progress from RGB only"
      }
    },
    {
      "role": "user",
      "content": [
        {
          "type": "input_text",
          "text": {
            "observation_step": 10,
            "robot_state": {
              "left_arm_joint_state": [-0.062215279787778854, 0.5246520638465881, 0.24756667017936707, -0.19188548624515533, 0.23804603517055511, 0.4471578598022461],
              "left_ee_joint_state": [0.9999999403953552],
              "left_ee_pose": [-0.28476595878601074, -0.3226848840713501, 0.9412476420402527, 0.802804172039032, -0.0001088881617761217, 0.27348461747169495, 0.5298221111297607],
              "right_arm_joint_state": [0.00028279327671043575, -3.247600375289039e-07, 7.937551060877013e-08, -3.831745232218964e-07, -1.899493690871168e-05, -1.4712188090015843e-07],
              "right_ee_joint_state": [0.9999999403953552],
              "right_ee_pose": [0.30044272541999817, -0.35229969024658203, 0.9214999675750732, 0.706893265247345, -1.4518835200760805e-07, 1.0947035633535052e-07, 0.7073202133178711]
            }
          }
        },
        {
          "type": "input_image",
          "image_url": "image-002.jpg",
          "detail": "original"
        },
        {
          "type": "input_text",
          "text": "<OBSERVATION_END step=\"10\"/>"
        }
      ]
    },
    {
      "type": "function_call",
      "name": "act",
      "call_id": "act-529a4225541d421e9414d74795f6bca9",
      "arguments": {
        "actions": [
          [0, 0.005, 0, -0.04, 0.04, -0.04, 1, 0, 0, 0, 0, 0, 0, 1],
          [0, 0.005, 0, -0.04, 0.04, -0.04, 1, 0, 0, 0, 0, 0, 0, 1],
          [0, 0.005, 0, -0.04, 0.04, -0.04, 1, 0, 0, 0, 0, 0, 0, 1],
          [0, 0.005, 0, -0.04, 0.04, -0.04, 1, 0, 0, 0, 0, 0, 0, 1],
          [0, 0.005, 0, -0.04, 0.04, -0.04, 1, 0, 0, 0, 0, 0, 0, 1],
          [0, 0.005, 0, -0.04, 0.04, -0.04, 1, 0, 0, 0, 0, 0, 0, 1],
          [0, 0.005, 0, -0.04, 0.04, -0.04, 1, 0, 0, 0, 0, 0, 0, 1],
          [0, 0.005, 0, -0.04, 0.04, -0.04, 1, 0, 0, 0, 0, 0, 0, 1],
          [0, 0.005, 0, -0.04, 0.04, -0.04, 1, 0, 0, 0, 0, 0, 0, 1],
          [0, 0.005, 0, -0.04, 0.04, -0.04, 1, 0, 0, 0, 0, 0, 0, 1]
        ],
        "execution_note": "Advance the open left gripper toward the set square’s left end while continuing its downward orientation at the current EE height. Keep the right arm stationary; grasp clearance remains uncertain."
      }
    },
    {
      "type": "function_call_output",
      "call_id": "act-529a4225541d421e9414d74795f6bca9",
      "output": {
        "executed_step_interval": [10, 20],
        "predicted_steps": 10,
        "dispatched_steps": 10,
        "executed_steps": 10,
        "unexecuted_steps": 0,
        "executed_prediction_indices_inclusive": [0, 9],
        "executed_command_ledger_sha256": "820db6cef74bfacbaed17b6279f7e8f0e10363c5d4c26e3c00704267469d2b89",
        "last_submitted_command": {
          "left_ee_pose": [-0.28476595878601074, -0.2726849317550659, 0.9412476420402527, 0.8053427338600159, -3.920740709872916e-06, 0.5184870362281799, 0.28739234805107117],
          "left_ee_joint_state": [1.0],
          "right_ee_pose": [0.30044272541999817, -0.35229969024658203, 0.9214999675750732, 0.706893265247345, -1.4518835200760805e-07, 1.0947035633535052e-07, 0.7073202133178711],
          "right_ee_joint_state": [1.0]
        },
        "latest_tracking": {
          "left": {
            "position_error_m": 0.000624797131204351,
            "orientation_error_rad": 0.010173359155984038
          },
          "right": {
            "position_error_m": 2.819320175084436e-05,
            "orientation_error_rad": 0.0003013499951376096
          }
        },
        "controller_events": [],
        "sampled_steps": [20],
        "terminal": false,
        "success": "not supplied to policy; infer progress from RGB only"
      }
    },
    {
      "role": "user",
      "content": [
        {
          "type": "input_text",
          "text": {
            "observation_step": 20,
            "robot_state": {
              "left_arm_joint_state": [-0.037244513630867004, 1.0472350120544434, 0.5395379066467285, -0.5390617251396179, 0.285196989774704, 1.0224472284317017],
              "left_ee_joint_state": [0.9999999403953552],
              "left_ee_pose": [-0.28481751680374146, -0.27330759167671204, 0.9412504434585571, 0.8058810234069824, -0.00021092155657242984, 0.5154054760932922, 0.2913980484008789],
              "right_arm_joint_state": [0.0005661488976329565, 4.032235949580354e-07, -7.087810871553302e-08, 1.1414694967015748e-07, -3.7411100493045524e-05, -5.221787446885173e-08],
              "right_ee_joint_state": [0.9999999403953552],
              "right_ee_pose": [0.3004145324230194, -0.35229960083961487, 0.9214999079704285, 0.7067866921424866, -1.0567999453314769e-07, 1.4152672633827024e-07, 0.7074267268180847]
            }
          }
        },
        {
          "type": "input_image",
          "image_url": "image-003.jpg",
          "detail": "original"
        },
        {
          "type": "input_text",
          "text": "<OBSERVATION_END step=\"20\"/>"
        }
      ]
    }
  ],
  "tool_choice": {
    "type": "function",
    "name": "act"
  },
  "parallel_tool_calls": false,
  "store": false,
  "reasoning": {
    "effort": "xhigh",
    "context": "all_turns",
    "summary": "auto"
  },
  "include": ["reasoning.encrypted_content"],
  "cache_boundaries": [
    {
      "input_index": 1,
      "content_index": 0
    },
    {
      "input_index": 2,
      "content_index": 2
    },
    {
      "input_index": 5,
      "content_index": 2
    }
  ],
  "prompt_cache_options": {
    "mode": "implicit",
    "ttl": "30m"
  },
  "prompt_cache_key": "robodojo-90f42218a0092a866642b043ba47760b"
}
```

</details>

<details>
<summary>实际提交给 Codex 的完整提示文本</summary>

```text
You are the decision policy for a simulated robot benchmark. Do not use shell, web, file tools, or delegate. All required observations are attached. Follow the robot task and action contract in the context below. Images are attached in attachment_index order; match each to its position in the chronological context. Earlier images are history, not current state. Return only JSON arguments for the act function: actions and execution_note. Do not return a function-call envelope. Never claim an action has executed before receiving execution feedback.
{"instructions": "Control dual ARX X5 from RGB, task instruction and proprioception using exactly one act call per turn. Reason internally; execution_note is a brief intent/uncertainty note. Do not access simulator object poses, rewards, task code or layouts.\n\nEE means link6, not fingertip/TCP. EE poses use environment-origin positions with world-aligned axes, meters, and quaternions [w,x,y,z]. Use the left arm in the robot's left workspace and the right arm in its right workspace. Do not cross the arms. Keep both arms in the selected elbow-up configuration and avoid downward elbow folding. Maintain configuration continuity throughout motion and leave a margin from full arm extension. Grippers use normalized opening targets: 0 fully closed, 1 fully open; keep 0 while holding. This is position control, not a force command. Reported gripper state is the previous command, not measured aperture or grasp success; judge retention from RGB.\n\nEach action row has 14 numbers: [left6,left_gripper,right6,right_gripper]. Use at most six decimal places. action_space=ee_delta: each arm6=[dx,dy,dz,rx,ry,rz], world translation in meters and world rotation-vector increments in radians, not Euler angles. Start from the latest observed EE pose; within a chunk accumulate from the previous requested target: p_next=p_previous+dxyz, q_next=exp(rotvec)*q_previous. Per step, translation norm <= 0.03m and rotation norm <= 0.15rad. Predict exactly 10 steps per act; execute at most 10. Commands run at 25Hz. After a tracking-guard interruption, replan from the latest observation. Tool receipts identify executed steps and discarded suffixes; rejected acts execute zero steps. Small tracking residuals do not prove grasping or completion. Tool images show the current observation after the executed prefix. Continue until the environment ends the episode.\n\nTRAIN examples are separate trajectories. Learn progression and action scale, then adapt to current RGB; do not blindly replay coordinates or assume matching object layouts. Plans are not evidence of execution or success.\n\nRetained LIVE chunks show a starting observation, an action call, an execution receipt, and the immediate ending observation. <TRAJECTORY_GAP> marks omitted history, not a continuous displayed transition. Summaries describe recorded execution and stated intent, not proof of task success. execution_note is retained verbatim as stated intent when a LIVE chunk is compressed. OBSERVATION_END closes the displayed camera views only; it never means the episode ended. Use the latest LIVE observation for current geometry.\n\nBefore each LIVE EE action, the controller rejects IK solutions with a joint change greater than 0.15 rad from the observed joints or the preceding accepted IK target. A rejected action moves neither arm nor gripper; the remaining chunk is discarded. Use the receipt to distinguish the executed prefix from rejected actions, and replan with smaller increments or another approach.\n\nImages are native 1920x480 triptychs: left wrist | head | right wrist, each 640x480. Head pixels map as uv_triptych = uv_head + [640,0].\n\nHead calibration is fixed per episode. TRAIN and TEST_RUNTIME matrices are separate; a TRAIN call-id prefix identifies its episode when calibrations differ. K=intrinsic_matrix for the supplied head tile after resizing, before layout offset. T=camera_to_environment maps USD camera axes (+X right,+Y up,-Z forward) to the EE environment frame in meters. Project p: u=inverse(T)@[p,1], v=[u.x,-u.y,-u.z], h=K@v, uv_head=h.xy/h.z for v.z>0. Pixels use continuous top-left coordinates; resizing scales them without a pixel-center correction. Head only; not wrist-camera calibration.", "input": [{"role": "user", "content": [{"type": "input_text", "text": "TASK:\nUse the set square to push the three blocks into a straight, aligned row, then reset the robot arm.\n\nOFFICIAL DESCRIPTION:\nThere is a set square and three blocks. The robot needs to use the set square to push the blocks until they are aligned in parallel in a straight row.\n\nOFFICIAL SCORING:\n- Score 0: The alignment, reset, or no-lift condition is not satisfied.\n- Score 100: The three cubes are in one straight aligned row, the robot returns to origin, and no cube has been lifted above the allowed height during the episode."}]}, {"role": "user", "content": [{"type": "input_text", "text": "{\"head_camera_calibration\":{\"source\":\"TEST_RUNTIME\",\"camera\":\"cam_head\",\"reference_step\":0,\"intrinsic_matrix\":[[288.1325378417969,0.0,320.0],[0.0,336.4643249511719,240.0],[0.0,0.0,1.0]],\"camera_to_environment\":[[0.9999999999999999,0.0,0.0,0.0],[0.0,0.8660253441153968,-0.5000001033497976,-0.4099999964237213],[0.0,0.5000001033497976,0.8660253441153968,1.3079999685287476],[0.0,0.0,0.0,1.0]]}}"}]}, {"role": "user", "content": [{"type": "input_text", "text": "{\"observation_step\": 0, \"robot_state\": {\"left_arm_joint_state\": [5.115578100012286e-13, -1.156115904982105e-15, 1.767066072491508e-17, 7.853062682560905e-16, -9.987136985467604e-13, 2.5006576670483227e-12], \"left_ee_joint_state\": [1.0], \"left_ee_pose\": [-0.2995290756225586, -0.35229986906051636, 0.921500027179718, 0.7069999575614929, -4.327419134142474e-08, -6.000607299938565e-08, 0.7072135210037231], \"right_arm_joint_state\": [5.115569426394906e-13, -1.1561103992679478e-15, 1.7667572032507807e-17, 7.853009213606109e-16, -9.98713048025457e-13, 2.5006572333674537e-12], \"right_ee_joint_state\": [1.0], \"right_ee_pose\": [0.3004709482192993, -0.35229986906051636, 0.921500027179718, 0.7069999575614929, -4.327419134142474e-08, -6.000607299938565e-08, 0.7072135210037231]}}"}, {"type": "image_attachment", "attachment_index": 1, "original_detail": "original"}, {"type": "input_text", "text": "<OBSERVATION_END step=\"0\"/>"}]}, {"type": "function_call", "name": "act", "call_id": "act-b1056c04ce714cda83e6bfecd24d223a", "arguments": "{\"actions\": [[0.0015, 0.003, 0.002, -0.04, 0.04, -0.04, 1, 0, 0, 0, 0, 0, 0, 1], [0.0015, 0.003, 0.002, -0.04, 0.04, -0.04, 1, 0, 0, 0, 0, 0, 0, 1], [0.0015, 0.003, 0.002, -0.04, 0.04, -0.04, 1, 0, 0, 0, 0, 0, 0, 1], [0.0015, 0.003, 0.002, -0.04, 0.04, -0.04, 1, 0, 0, 0, 0, 0, 0, 1], [0.0015, 0.003, 0.002, -0.04, 0.04, -0.04, 1, 0, 0, 0, 0, 0, 0, 1], [0.0015, 0.003, 0.002, -0.04, 0.04, -0.04, 1, 0, 0, 0, 0, 0, 0, 1], [0.0015, 0.003, 0.002, -0.04, 0.04, -0.04, 1, 0, 0, 0, 0, 0, 0, 1], [0.0015, 0.003, 0.002, -0.04, 0.04, -0.04, 1, 0, 0, 0, 0, 0, 0, 1], [0.0015, 0.003, 0.002, -0.04, 0.04, -0.04, 1, 0, 0, 0, 0, 0, 0, 1], [0.0015, 0.003, 0.002, -0.04, 0.04, -0.04, 1, 0, 0, 0, 0, 0, 0, 1]], \"execution_note\": \"Begin approaching the set square\\u2019s left end with the left gripper open, gradually orienting downward above the table. Keep the right arm stationary; grasp clearance remains uncertain.\"}"}, {"type": "function_call_output", "call_id": "act-b1056c04ce714cda83e6bfecd24d223a", "output": "{\"executed_step_interval\": [0, 10], \"predicted_steps\": 10, \"dispatched_steps\": 10, \"executed_steps\": 10, \"unexecuted_steps\": 0, \"executed_prediction_indices_inclusive\": [0, 9], \"executed_command_ledger_sha256\": \"9ab7fa1b878dba307cc0abb126f53866d6408205c78089b560155d76abca93b4\", \"last_submitted_command\": {\"left_ee_pose\": [-0.2845289707183838, -0.3222999572753906, 0.9414997696876526, 0.8036333322525024, 4.18071067542769e-05, 0.27721962332725525, 0.5266144871711731], \"left_ee_joint_state\": [1.0], \"right_ee_pose\": [0.3004709482192993, -0.35229986906051636, 0.921500027179718, 0.7070000171661377, -4.327419489413842e-08, -6.000608010481301e-08, 0.7072135806083679], \"right_ee_joint_state\": [1.0]}, \"latest_tracking\": {\"left\": {\"position_error_m\": 0.0005175908934946521, \"orientation_error_rad\": 0.009989872608381224}, \"right\": {\"position_error_m\": 2.8223428699037218e-05, \"orientation_error_rad\": 0.00030177172405926236}}, \"controller_events\": [], \"sampled_steps\": [10], \"terminal\": false, \"success\": \"not supplied to policy; infer progress from RGB only\"}"}, {"role": "user", "content": [{"type": "input_text", "text": "{\"observation_step\": 10, \"robot_state\": {\"left_arm_joint_state\": [-0.062215279787778854, 0.5246520638465881, 0.24756667017936707, -0.19188548624515533, 0.23804603517055511, 0.4471578598022461], \"left_ee_joint_state\": [0.9999999403953552], \"left_ee_pose\": [-0.28476595878601074, -0.3226848840713501, 0.9412476420402527, 0.802804172039032, -0.0001088881617761217, 0.27348461747169495, 0.5298221111297607], \"right_arm_joint_state\": [0.00028279327671043575, -3.247600375289039e-07, 7.937551060877013e-08, -3.831745232218964e-07, -1.899493690871168e-05, -1.4712188090015843e-07], \"right_ee_joint_state\": [0.9999999403953552], \"right_ee_pose\": [0.30044272541999817, -0.35229969024658203, 0.9214999675750732, 0.706893265247345, -1.4518835200760805e-07, 1.0947035633535052e-07, 0.7073202133178711]}}"}, {"type": "image_attachment", "attachment_index": 2, "original_detail": "original"}, {"type": "input_text", "text": "<OBSERVATION_END step=\"10\"/>"}]}, {"type": "function_call", "name": "act", "call_id": "act-529a4225541d421e9414d74795f6bca9", "arguments": "{\"actions\": [[0, 0.005, 0, -0.04, 0.04, -0.04, 1, 0, 0, 0, 0, 0, 0, 1], [0, 0.005, 0, -0.04, 0.04, -0.04, 1, 0, 0, 0, 0, 0, 0, 1], [0, 0.005, 0, -0.04, 0.04, -0.04, 1, 0, 0, 0, 0, 0, 0, 1], [0, 0.005, 0, -0.04, 0.04, -0.04, 1, 0, 0, 0, 0, 0, 0, 1], [0, 0.005, 0, -0.04, 0.04, -0.04, 1, 0, 0, 0, 0, 0, 0, 1], [0, 0.005, 0, -0.04, 0.04, -0.04, 1, 0, 0, 0, 0, 0, 0, 1], [0, 0.005, 0, -0.04, 0.04, -0.04, 1, 0, 0, 0, 0, 0, 0, 1], [0, 0.005, 0, -0.04, 0.04, -0.04, 1, 0, 0, 0, 0, 0, 0, 1], [0, 0.005, 0, -0.04, 0.04, -0.04, 1, 0, 0, 0, 0, 0, 0, 1], [0, 0.005, 0, -0.04, 0.04, -0.04, 1, 0, 0, 0, 0, 0, 0, 1]], \"execution_note\": \"Advance the open left gripper toward the set square\\u2019s left end while continuing its downward orientation at the current EE height. Keep the right arm stationary; grasp clearance remains uncertain.\"}"}, {"type": "function_call_output", "call_id": "act-529a4225541d421e9414d74795f6bca9", "output": "{\"executed_step_interval\": [10, 20], \"predicted_steps\": 10, \"dispatched_steps\": 10, \"executed_steps\": 10, \"unexecuted_steps\": 0, \"executed_prediction_indices_inclusive\": [0, 9], \"executed_command_ledger_sha256\": \"820db6cef74bfacbaed17b6279f7e8f0e10363c5d4c26e3c00704267469d2b89\", \"last_submitted_command\": {\"left_ee_pose\": [-0.28476595878601074, -0.2726849317550659, 0.9412476420402527, 0.8053427338600159, -3.920740709872916e-06, 0.5184870362281799, 0.28739234805107117], \"left_ee_joint_state\": [1.0], \"right_ee_pose\": [0.30044272541999817, -0.35229969024658203, 0.9214999675750732, 0.706893265247345, -1.4518835200760805e-07, 1.0947035633535052e-07, 0.7073202133178711], \"right_ee_joint_state\": [1.0]}, \"latest_tracking\": {\"left\": {\"position_error_m\": 0.000624797131204351, \"orientation_error_rad\": 0.010173359155984038}, \"right\": {\"position_error_m\": 2.819320175084436e-05, \"orientation_error_rad\": 0.0003013499951376096}}, \"controller_events\": [], \"sampled_steps\": [20], \"terminal\": false, \"success\": \"not supplied to policy; infer progress from RGB only\"}"}, {"role": "user", "content": [{"type": "input_text", "text": "{\"observation_step\": 20, \"robot_state\": {\"left_arm_joint_state\": [-0.037244513630867004, 1.0472350120544434, 0.5395379066467285, -0.5390617251396179, 0.285196989774704, 1.0224472284317017], \"left_ee_joint_state\": [0.9999999403953552], \"left_ee_pose\": [-0.28481751680374146, -0.27330759167671204, 0.9412504434585571, 0.8058810234069824, -0.00021092155657242984, 0.5154054760932922, 0.2913980484008789], \"right_arm_joint_state\": [0.0005661488976329565, 4.032235949580354e-07, -7.087810871553302e-08, 1.1414694967015748e-07, -3.7411100493045524e-05, -5.221787446885173e-08], \"right_ee_joint_state\": [0.9999999403953552], \"right_ee_pose\": [0.3004145324230194, -0.35229960083961487, 0.9214999079704285, 0.7067866921424866, -1.0567999453314769e-07, 1.4152672633827024e-07, 0.7074267268180847]}}"}, {"type": "image_attachment", "attachment_index": 3, "original_detail": "original"}, {"type": "input_text", "text": "<OBSERVATION_END step=\"20\"/>"}]}]}
```

</details>

<details>
<summary>Codex 输出约束与完整模型输出</summary>

输出约束：

```json
{
  "type": "object",
  "additionalProperties": false,
  "properties": {
    "actions": {
      "type": "array",
      "minItems": 10,
      "maxItems": 10,
      "items": {
        "type": "array",
        "minItems": 14,
        "maxItems": 14,
        "items": {
          "type": "number"
        }
      }
    },
    "execution_note": {
      "type": "string",
      "maxLength": 400
    }
  },
  "required": ["actions", "execution_note"]
}
```

模型实际返回的动作 JSON：

```json
{
  "actions": [
    [0, 0.005, -0.002, -0.04, 0.04, -0.04, 1, 0, 0, 0, 0, 0, 0, 1],
    [0, 0.005, -0.002, -0.04, 0.04, -0.04, 1, 0, 0, 0, 0, 0, 0, 1],
    [0, 0.005, -0.002, -0.04, 0.04, -0.04, 1, 0, 0, 0, 0, 0, 0, 1],
    [0, 0.005, -0.002, -0.04, 0.04, -0.04, 1, 0, 0, 0, 0, 0, 0, 1],
    [0, 0.005, -0.002, -0.04, 0.04, -0.04, 1, 0, 0, 0, 0, 0, 0, 1],
    [0, 0.005, -0.002, -0.04, 0.04, -0.04, 1, 0, 0, 0, 0, 0, 0, 1],
    [0, 0.005, -0.002, -0.04, 0.04, -0.04, 1, 0, 0, 0, 0, 0, 0, 1],
    [0, 0.005, -0.002, -0.04, 0.04, -0.04, 1, 0, 0, 0, 0, 0, 0, 1],
    [0, 0.005, -0.002, -0.04, 0.04, -0.04, 1, 0, 0, 0, 0, 0, 0, 1],
    [0, 0.005, -0.002, -0.04, 0.04, -0.04, 1, 0, 0, 0, 0, 0, 0, 1]
  ],
  "execution_note": "Continue orienting the open left gripper downward and approach the set square’s left end with a slight descent. Keep the right arm stationary; grasp clearance remains uncertain."
}
```

OpenRSI 适配器封装后的响应（阅读视图）：

```json
{
  "id": "codex-f0ee7c05d467439c9c5f70fe7867f6eb",
  "status": "completed",
  "output": [
    {
      "type": "function_call",
      "name": "act",
      "call_id": "act-1cfe80a45c0741a5a91043efe8b3b2f9",
      "arguments": {
        "actions": [
          [0, 0.005, -0.002, -0.04, 0.04, -0.04, 1, 0, 0, 0, 0, 0, 0, 1],
          [0, 0.005, -0.002, -0.04, 0.04, -0.04, 1, 0, 0, 0, 0, 0, 0, 1],
          [0, 0.005, -0.002, -0.04, 0.04, -0.04, 1, 0, 0, 0, 0, 0, 0, 1],
          [0, 0.005, -0.002, -0.04, 0.04, -0.04, 1, 0, 0, 0, 0, 0, 0, 1],
          [0, 0.005, -0.002, -0.04, 0.04, -0.04, 1, 0, 0, 0, 0, 0, 0, 1],
          [0, 0.005, -0.002, -0.04, 0.04, -0.04, 1, 0, 0, 0, 0, 0, 0, 1],
          [0, 0.005, -0.002, -0.04, 0.04, -0.04, 1, 0, 0, 0, 0, 0, 0, 1],
          [0, 0.005, -0.002, -0.04, 0.04, -0.04, 1, 0, 0, 0, 0, 0, 0, 1],
          [0, 0.005, -0.002, -0.04, 0.04, -0.04, 1, 0, 0, 0, 0, 0, 0, 1],
          [0, 0.005, -0.002, -0.04, 0.04, -0.04, 1, 0, 0, 0, 0, 0, 0, 1]
        ],
        "execution_note": "Continue orienting the open left gripper downward and approach the set square’s left end with a slight descent. Keep the right arm stationary; grasp clearance remains uncertain."
      }
    }
  ],
  "usage": {
    "input_tokens": 22541,
    "output_tokens": 3533,
    "input_tokens_details": {
      "cached_tokens": 0
    }
  }
}
```

</details>

## 第 30 步的完整输入与输出

<details>
<summary>完整结构化请求（阅读视图）</summary>

```json
{
  "model": "gpt-6-astra",
  "instructions": "Control dual ARX X5 from RGB, task instruction and proprioception using exactly one act call per turn. Reason internally; execution_note is a brief intent/uncertainty note. Do not access simulator object poses, rewards, task code or layouts.\n\nEE means link6, not fingertip/TCP. EE poses use environment-origin positions with world-aligned axes, meters, and quaternions [w,x,y,z]. Use the left arm in the robot's left workspace and the right arm in its right workspace. Do not cross the arms. Keep both arms in the selected elbow-up configuration and avoid downward elbow folding. Maintain configuration continuity throughout motion and leave a margin from full arm extension. Grippers use normalized opening targets: 0 fully closed, 1 fully open; keep 0 while holding. This is position control, not a force command. Reported gripper state is the previous command, not measured aperture or grasp success; judge retention from RGB.\n\nEach action row has 14 numbers: [left6,left_gripper,right6,right_gripper]. Use at most six decimal places. action_space=ee_delta: each arm6=[dx,dy,dz,rx,ry,rz], world translation in meters and world rotation-vector increments in radians, not Euler angles. Start from the latest observed EE pose; within a chunk accumulate from the previous requested target: p_next=p_previous+dxyz, q_next=exp(rotvec)*q_previous. Per step, translation norm <= 0.03m and rotation norm <= 0.15rad. Predict exactly 10 steps per act; execute at most 10. Commands run at 25Hz. After a tracking-guard interruption, replan from the latest observation. Tool receipts identify executed steps and discarded suffixes; rejected acts execute zero steps. Small tracking residuals do not prove grasping or completion. Tool images show the current observation after the executed prefix. Continue until the environment ends the episode.\n\nTRAIN examples are separate trajectories. Learn progression and action scale, then adapt to current RGB; do not blindly replay coordinates or assume matching object layouts. Plans are not evidence of execution or success.\n\nRetained LIVE chunks show a starting observation, an action call, an execution receipt, and the immediate ending observation. <TRAJECTORY_GAP> marks omitted history, not a continuous displayed transition. Summaries describe recorded execution and stated intent, not proof of task success. execution_note is retained verbatim as stated intent when a LIVE chunk is compressed. OBSERVATION_END closes the displayed camera views only; it never means the episode ended. Use the latest LIVE observation for current geometry.\n\nBefore each LIVE EE action, the controller rejects IK solutions with a joint change greater than 0.15 rad from the observed joints or the preceding accepted IK target. A rejected action moves neither arm nor gripper; the remaining chunk is discarded. Use the receipt to distinguish the executed prefix from rejected actions, and replan with smaller increments or another approach.\n\nImages are native 1920x480 triptychs: left wrist | head | right wrist, each 640x480. Head pixels map as uv_triptych = uv_head + [640,0].\n\nHead calibration is fixed per episode. TRAIN and TEST_RUNTIME matrices are separate; a TRAIN call-id prefix identifies its episode when calibrations differ. K=intrinsic_matrix for the supplied head tile after resizing, before layout offset. T=camera_to_environment maps USD camera axes (+X right,+Y up,-Z forward) to the EE environment frame in meters. Project p: u=inverse(T)@[p,1], v=[u.x,-u.y,-u.z], h=K@v, uv_head=h.xy/h.z for v.z>0. Pixels use continuous top-left coordinates; resizing scales them without a pixel-center correction. Head only; not wrist-camera calibration.",
  "tools": [
    {
      "type": "function",
      "name": "act",
      "strict": true,
      "description": "Submit predicted action tensor [T,14]. Receive actual executed range and current RGB views.",
      "parameters": {
        "type": "object",
        "additionalProperties": false,
        "properties": {
          "actions": {
            "type": "array",
            "minItems": 10,
            "maxItems": 10,
            "items": {
              "type": "array",
              "minItems": 14,
              "maxItems": 14,
              "items": {
                "type": "number"
              }
            }
          },
          "execution_note": {
            "type": "string",
            "maxLength": 400
          }
        },
        "required": ["actions", "execution_note"]
      }
    }
  ],
  "input": [
    {
      "role": "user",
      "content": [
        {
          "type": "input_text",
          "text": "TASK:\nUse the set square to push the three blocks into a straight, aligned row, then reset the robot arm.\n\nOFFICIAL DESCRIPTION:\nThere is a set square and three blocks. The robot needs to use the set square to push the blocks until they are aligned in parallel in a straight row.\n\nOFFICIAL SCORING:\n- Score 0: The alignment, reset, or no-lift condition is not satisfied.\n- Score 100: The three cubes are in one straight aligned row, the robot returns to origin, and no cube has been lifted above the allowed height during the episode."
        }
      ]
    },
    {
      "role": "user",
      "content": [
        {
          "type": "input_text",
          "text": {
            "head_camera_calibration": {
              "source": "TEST_RUNTIME",
              "camera": "cam_head",
              "reference_step": 0,
              "intrinsic_matrix": [
                [288.1325378417969, 0.0, 320.0],
                [0.0, 336.4643249511719, 240.0],
                [0.0, 0.0, 1.0]
              ],
              "camera_to_environment": [
                [0.9999999999999999, 0.0, 0.0, 0.0],
                [0.0, 0.8660253441153968, -0.5000001033497976, -0.4099999964237213],
                [0.0, 0.5000001033497976, 0.8660253441153968, 1.3079999685287476],
                [0.0, 0.0, 0.0, 1.0]
              ]
            }
          }
        }
      ]
    },
    {
      "role": "user",
      "content": [
        {
          "type": "input_text",
          "text": {
            "observation_step": 0,
            "robot_state": {
              "left_arm_joint_state": [5.115578100012286e-13, -1.156115904982105e-15, 1.767066072491508e-17, 7.853062682560905e-16, -9.987136985467604e-13, 2.5006576670483227e-12],
              "left_ee_joint_state": [1.0],
              "left_ee_pose": [-0.2995290756225586, -0.35229986906051636, 0.921500027179718, 0.7069999575614929, -4.327419134142474e-08, -6.000607299938565e-08, 0.7072135210037231],
              "right_arm_joint_state": [5.115569426394906e-13, -1.1561103992679478e-15, 1.7667572032507807e-17, 7.853009213606109e-16, -9.98713048025457e-13, 2.5006572333674537e-12],
              "right_ee_joint_state": [1.0],
              "right_ee_pose": [0.3004709482192993, -0.35229986906051636, 0.921500027179718, 0.7069999575614929, -4.327419134142474e-08, -6.000607299938565e-08, 0.7072135210037231]
            }
          }
        },
        {
          "type": "input_image",
          "image_url": "image-001.jpg",
          "detail": "original"
        },
        {
          "type": "input_text",
          "text": "<OBSERVATION_END step=\"0\"/>"
        }
      ]
    },
    {
      "type": "function_call",
      "name": "act",
      "call_id": "act-b1056c04ce714cda83e6bfecd24d223a",
      "arguments": {
        "actions": [
          [0.0015, 0.003, 0.002, -0.04, 0.04, -0.04, 1, 0, 0, 0, 0, 0, 0, 1],
          [0.0015, 0.003, 0.002, -0.04, 0.04, -0.04, 1, 0, 0, 0, 0, 0, 0, 1],
          [0.0015, 0.003, 0.002, -0.04, 0.04, -0.04, 1, 0, 0, 0, 0, 0, 0, 1],
          [0.0015, 0.003, 0.002, -0.04, 0.04, -0.04, 1, 0, 0, 0, 0, 0, 0, 1],
          [0.0015, 0.003, 0.002, -0.04, 0.04, -0.04, 1, 0, 0, 0, 0, 0, 0, 1],
          [0.0015, 0.003, 0.002, -0.04, 0.04, -0.04, 1, 0, 0, 0, 0, 0, 0, 1],
          [0.0015, 0.003, 0.002, -0.04, 0.04, -0.04, 1, 0, 0, 0, 0, 0, 0, 1],
          [0.0015, 0.003, 0.002, -0.04, 0.04, -0.04, 1, 0, 0, 0, 0, 0, 0, 1],
          [0.0015, 0.003, 0.002, -0.04, 0.04, -0.04, 1, 0, 0, 0, 0, 0, 0, 1],
          [0.0015, 0.003, 0.002, -0.04, 0.04, -0.04, 1, 0, 0, 0, 0, 0, 0, 1]
        ],
        "execution_note": "Begin approaching the set square’s left end with the left gripper open, gradually orienting downward above the table. Keep the right arm stationary; grasp clearance remains uncertain."
      }
    },
    {
      "type": "function_call_output",
      "call_id": "act-b1056c04ce714cda83e6bfecd24d223a",
      "output": {
        "executed_step_interval": [0, 10],
        "predicted_steps": 10,
        "dispatched_steps": 10,
        "executed_steps": 10,
        "unexecuted_steps": 0,
        "executed_prediction_indices_inclusive": [0, 9],
        "executed_command_ledger_sha256": "9ab7fa1b878dba307cc0abb126f53866d6408205c78089b560155d76abca93b4",
        "last_submitted_command": {
          "left_ee_pose": [-0.2845289707183838, -0.3222999572753906, 0.9414997696876526, 0.8036333322525024, 4.18071067542769e-05, 0.27721962332725525, 0.5266144871711731],
          "left_ee_joint_state": [1.0],
          "right_ee_pose": [0.3004709482192993, -0.35229986906051636, 0.921500027179718, 0.7070000171661377, -4.327419489413842e-08, -6.000608010481301e-08, 0.7072135806083679],
          "right_ee_joint_state": [1.0]
        },
        "latest_tracking": {
          "left": {
            "position_error_m": 0.0005175908934946521,
            "orientation_error_rad": 0.009989872608381224
          },
          "right": {
            "position_error_m": 2.8223428699037218e-05,
            "orientation_error_rad": 0.00030177172405926236
          }
        },
        "controller_events": [],
        "sampled_steps": [10],
        "terminal": false,
        "success": "not supplied to policy; infer progress from RGB only"
      }
    },
    {
      "role": "user",
      "content": [
        {
          "type": "input_text",
          "text": {
            "observation_step": 10,
            "robot_state": {
              "left_arm_joint_state": [-0.062215279787778854, 0.5246520638465881, 0.24756667017936707, -0.19188548624515533, 0.23804603517055511, 0.4471578598022461],
              "left_ee_joint_state": [0.9999999403953552],
              "left_ee_pose": [-0.28476595878601074, -0.3226848840713501, 0.9412476420402527, 0.802804172039032, -0.0001088881617761217, 0.27348461747169495, 0.5298221111297607],
              "right_arm_joint_state": [0.00028279327671043575, -3.247600375289039e-07, 7.937551060877013e-08, -3.831745232218964e-07, -1.899493690871168e-05, -1.4712188090015843e-07],
              "right_ee_joint_state": [0.9999999403953552],
              "right_ee_pose": [0.30044272541999817, -0.35229969024658203, 0.9214999675750732, 0.706893265247345, -1.4518835200760805e-07, 1.0947035633535052e-07, 0.7073202133178711]
            }
          }
        },
        {
          "type": "input_image",
          "image_url": "image-002.jpg",
          "detail": "original"
        },
        {
          "type": "input_text",
          "text": "<OBSERVATION_END step=\"10\"/>"
        }
      ]
    },
    {
      "role": "user",
      "content": [
        {
          "type": "input_text",
          "text": "<TRAJECTORY_GAP>{\"source\":\"LIVE\",\"reason\":\"compressed_history\",\"omitted_action_interval\":[10,20],\"interval_convention\":\"[start,end)\",\"notice\":\"Intermediate actions and observations are not shown. Do not infer continuity or task success across this gap.\",\"summary\":{\"chunks\":[{\"action_interval\":[10,20],\"execution\":{\"executed_steps\":10,\"predicted_steps\":10,\"discarded_prediction_steps\":0,\"execution_note\":\"Advance the open left gripper toward the set square’s left end while continuing its downward orientation at the current EE height. Keep the right arm stationary; grasp clearance remains uncertain.\",\"controller_interrupted\":false}}]},\"summary_scope\":\"Reported action intent or execution metadata; not verified visual outcome or task success.\"}</TRAJECTORY_GAP>"
        }
      ]
    },
    {
      "role": "user",
      "content": [
        {
          "type": "input_text",
          "text": {
            "observation_step": 20,
            "robot_state": {
              "left_arm_joint_state": [-0.037244513630867004, 1.0472350120544434, 0.5395379066467285, -0.5390617251396179, 0.285196989774704, 1.0224472284317017],
              "left_ee_joint_state": [0.9999999403953552],
              "left_ee_pose": [-0.28481751680374146, -0.27330759167671204, 0.9412504434585571, 0.8058810234069824, -0.00021092155657242984, 0.5154054760932922, 0.2913980484008789],
              "right_arm_joint_state": [0.0005661488976329565, 4.032235949580354e-07, -7.087810871553302e-08, 1.1414694967015748e-07, -3.7411100493045524e-05, -5.221787446885173e-08],
              "right_ee_joint_state": [0.9999999403953552],
              "right_ee_pose": [0.3004145324230194, -0.35229960083961487, 0.9214999079704285, 0.7067866921424866, -1.0567999453314769e-07, 1.4152672633827024e-07, 0.7074267268180847]
            }
          }
        },
        {
          "type": "input_image",
          "image_url": "image-003.jpg",
          "detail": "original"
        },
        {
          "type": "input_text",
          "text": "<OBSERVATION_END step=\"20\"/>"
        }
      ]
    },
    {
      "type": "function_call",
      "name": "act",
      "call_id": "act-1cfe80a45c0741a5a91043efe8b3b2f9",
      "arguments": {
        "actions": [
          [0, 0.005, -0.002, -0.04, 0.04, -0.04, 1, 0, 0, 0, 0, 0, 0, 1],
          [0, 0.005, -0.002, -0.04, 0.04, -0.04, 1, 0, 0, 0, 0, 0, 0, 1],
          [0, 0.005, -0.002, -0.04, 0.04, -0.04, 1, 0, 0, 0, 0, 0, 0, 1],
          [0, 0.005, -0.002, -0.04, 0.04, -0.04, 1, 0, 0, 0, 0, 0, 0, 1],
          [0, 0.005, -0.002, -0.04, 0.04, -0.04, 1, 0, 0, 0, 0, 0, 0, 1],
          [0, 0.005, -0.002, -0.04, 0.04, -0.04, 1, 0, 0, 0, 0, 0, 0, 1],
          [0, 0.005, -0.002, -0.04, 0.04, -0.04, 1, 0, 0, 0, 0, 0, 0, 1],
          [0, 0.005, -0.002, -0.04, 0.04, -0.04, 1, 0, 0, 0, 0, 0, 0, 1],
          [0, 0.005, -0.002, -0.04, 0.04, -0.04, 1, 0, 0, 0, 0, 0, 0, 1],
          [0, 0.005, -0.002, -0.04, 0.04, -0.04, 1, 0, 0, 0, 0, 0, 0, 1]
        ],
        "execution_note": "Continue orienting the open left gripper downward and approach the set square’s left end with a slight descent. Keep the right arm stationary; grasp clearance remains uncertain."
      }
    },
    {
      "type": "function_call_output",
      "call_id": "act-1cfe80a45c0741a5a91043efe8b3b2f9",
      "output": {
        "executed_step_interval": [20, 30],
        "predicted_steps": 10,
        "dispatched_steps": 10,
        "executed_steps": 10,
        "unexecuted_steps": 0,
        "executed_prediction_indices_inclusive": [0, 9],
        "executed_command_ledger_sha256": "36d4b70a1494b24ff68f3e56b0160b7b186c4052bc82ceef2f2062973549ce11",
        "last_submitted_command": {
          "left_ee_pose": [-0.28481751680374146, -0.22330763936042786, 0.9212507009506226, 0.7140576243400574, -1.754531876940746e-05, 0.699923574924469, 0.015125880017876625],
          "left_ee_joint_state": [1.0],
          "right_ee_pose": [0.3004145324230194, -0.35229960083961487, 0.9214999079704285, 0.7067866921424866, -1.0567999453314769e-07, 1.4152672633827024e-07, 0.7074267268180847],
          "right_ee_joint_state": [1.0]
        },
        "latest_tracking": {
          "left": {
            "position_error_m": 0.00306759662717892,
            "orientation_error_rad": 0.01932758062002633
          },
          "right": {
            "position_error_m": 2.8163510023097233e-05,
            "orientation_error_rad": 0.00030151893894401333
          }
        },
        "controller_events": [],
        "sampled_steps": [30],
        "terminal": false,
        "success": "not supplied to policy; infer progress from RGB only"
      }
    },
    {
      "role": "user",
      "content": [
        {
          "type": "input_text",
          "text": {
            "observation_step": 30,
            "robot_state": {
              "left_arm_joint_state": [-0.06533029675483704, 1.4815492630004883, 0.8141482472419739, -0.8651058673858643, 0.029124364256858826, 1.4795818328857422],
              "left_ee_joint_state": [0.9999999403953552],
              "left_ee_pose": [-0.283890038728714, -0.22330433130264282, 0.9241747260093689, 0.7181636095046997, 0.0036322360392659903, 0.6955247521400452, 0.02174845151603222],
              "right_arm_joint_state": [0.0008493257919326425, -1.0175202902473757e-07, -1.7077302061352384e-07, -2.8240532401468954e-07, -5.5584685469511896e-05, 4.9015625336323865e-08],
              "right_ee_joint_state": [0.9999999403953552],
              "right_ee_pose": [0.30038636922836304, -0.3522994816303253, 0.9214999675750732, 0.7066799998283386, -3.6230705546813624e-08, -5.379817480388738e-08, 0.7075332403182983]
            }
          }
        },
        {
          "type": "input_image",
          "image_url": "image-004.jpg",
          "detail": "original"
        },
        {
          "type": "input_text",
          "text": "<OBSERVATION_END step=\"30\"/>"
        }
      ]
    }
  ],
  "tool_choice": {
    "type": "function",
    "name": "act"
  },
  "parallel_tool_calls": false,
  "store": false,
  "reasoning": {
    "effort": "xhigh",
    "context": "all_turns",
    "summary": "auto"
  },
  "include": ["reasoning.encrypted_content"],
  "cache_boundaries": [
    {
      "input_index": 1,
      "content_index": 0
    },
    {
      "input_index": 2,
      "content_index": 2
    },
    {
      "input_index": 5,
      "content_index": 2
    },
    {
      "input_index": 6,
      "content_index": 0
    },
    {
      "input_index": 7,
      "content_index": 2
    },
    {
      "input_index": 10,
      "content_index": 2
    }
  ],
  "prompt_cache_options": {
    "mode": "implicit",
    "ttl": "30m"
  },
  "prompt_cache_key": "robodojo-90f42218a0092a866642b043ba47760b"
}
```

</details>

<details>
<summary>实际提交给 Codex 的完整提示文本</summary>

```text
You are the decision policy for a simulated robot benchmark. Do not use shell, web, file tools, or delegate. All required observations are attached. Follow the robot task and action contract in the context below. Images are attached in attachment_index order; match each to its position in the chronological context. Earlier images are history, not current state. Return only JSON arguments for the act function: actions and execution_note. Do not return a function-call envelope. Never claim an action has executed before receiving execution feedback.
{"instructions": "Control dual ARX X5 from RGB, task instruction and proprioception using exactly one act call per turn. Reason internally; execution_note is a brief intent/uncertainty note. Do not access simulator object poses, rewards, task code or layouts.\n\nEE means link6, not fingertip/TCP. EE poses use environment-origin positions with world-aligned axes, meters, and quaternions [w,x,y,z]. Use the left arm in the robot's left workspace and the right arm in its right workspace. Do not cross the arms. Keep both arms in the selected elbow-up configuration and avoid downward elbow folding. Maintain configuration continuity throughout motion and leave a margin from full arm extension. Grippers use normalized opening targets: 0 fully closed, 1 fully open; keep 0 while holding. This is position control, not a force command. Reported gripper state is the previous command, not measured aperture or grasp success; judge retention from RGB.\n\nEach action row has 14 numbers: [left6,left_gripper,right6,right_gripper]. Use at most six decimal places. action_space=ee_delta: each arm6=[dx,dy,dz,rx,ry,rz], world translation in meters and world rotation-vector increments in radians, not Euler angles. Start from the latest observed EE pose; within a chunk accumulate from the previous requested target: p_next=p_previous+dxyz, q_next=exp(rotvec)*q_previous. Per step, translation norm <= 0.03m and rotation norm <= 0.15rad. Predict exactly 10 steps per act; execute at most 10. Commands run at 25Hz. After a tracking-guard interruption, replan from the latest observation. Tool receipts identify executed steps and discarded suffixes; rejected acts execute zero steps. Small tracking residuals do not prove grasping or completion. Tool images show the current observation after the executed prefix. Continue until the environment ends the episode.\n\nTRAIN examples are separate trajectories. Learn progression and action scale, then adapt to current RGB; do not blindly replay coordinates or assume matching object layouts. Plans are not evidence of execution or success.\n\nRetained LIVE chunks show a starting observation, an action call, an execution receipt, and the immediate ending observation. <TRAJECTORY_GAP> marks omitted history, not a continuous displayed transition. Summaries describe recorded execution and stated intent, not proof of task success. execution_note is retained verbatim as stated intent when a LIVE chunk is compressed. OBSERVATION_END closes the displayed camera views only; it never means the episode ended. Use the latest LIVE observation for current geometry.\n\nBefore each LIVE EE action, the controller rejects IK solutions with a joint change greater than 0.15 rad from the observed joints or the preceding accepted IK target. A rejected action moves neither arm nor gripper; the remaining chunk is discarded. Use the receipt to distinguish the executed prefix from rejected actions, and replan with smaller increments or another approach.\n\nImages are native 1920x480 triptychs: left wrist | head | right wrist, each 640x480. Head pixels map as uv_triptych = uv_head + [640,0].\n\nHead calibration is fixed per episode. TRAIN and TEST_RUNTIME matrices are separate; a TRAIN call-id prefix identifies its episode when calibrations differ. K=intrinsic_matrix for the supplied head tile after resizing, before layout offset. T=camera_to_environment maps USD camera axes (+X right,+Y up,-Z forward) to the EE environment frame in meters. Project p: u=inverse(T)@[p,1], v=[u.x,-u.y,-u.z], h=K@v, uv_head=h.xy/h.z for v.z>0. Pixels use continuous top-left coordinates; resizing scales them without a pixel-center correction. Head only; not wrist-camera calibration.", "input": [{"role": "user", "content": [{"type": "input_text", "text": "TASK:\nUse the set square to push the three blocks into a straight, aligned row, then reset the robot arm.\n\nOFFICIAL DESCRIPTION:\nThere is a set square and three blocks. The robot needs to use the set square to push the blocks until they are aligned in parallel in a straight row.\n\nOFFICIAL SCORING:\n- Score 0: The alignment, reset, or no-lift condition is not satisfied.\n- Score 100: The three cubes are in one straight aligned row, the robot returns to origin, and no cube has been lifted above the allowed height during the episode."}]}, {"role": "user", "content": [{"type": "input_text", "text": "{\"head_camera_calibration\":{\"source\":\"TEST_RUNTIME\",\"camera\":\"cam_head\",\"reference_step\":0,\"intrinsic_matrix\":[[288.1325378417969,0.0,320.0],[0.0,336.4643249511719,240.0],[0.0,0.0,1.0]],\"camera_to_environment\":[[0.9999999999999999,0.0,0.0,0.0],[0.0,0.8660253441153968,-0.5000001033497976,-0.4099999964237213],[0.0,0.5000001033497976,0.8660253441153968,1.3079999685287476],[0.0,0.0,0.0,1.0]]}}"}]}, {"role": "user", "content": [{"type": "input_text", "text": "{\"observation_step\": 0, \"robot_state\": {\"left_arm_joint_state\": [5.115578100012286e-13, -1.156115904982105e-15, 1.767066072491508e-17, 7.853062682560905e-16, -9.987136985467604e-13, 2.5006576670483227e-12], \"left_ee_joint_state\": [1.0], \"left_ee_pose\": [-0.2995290756225586, -0.35229986906051636, 0.921500027179718, 0.7069999575614929, -4.327419134142474e-08, -6.000607299938565e-08, 0.7072135210037231], \"right_arm_joint_state\": [5.115569426394906e-13, -1.1561103992679478e-15, 1.7667572032507807e-17, 7.853009213606109e-16, -9.98713048025457e-13, 2.5006572333674537e-12], \"right_ee_joint_state\": [1.0], \"right_ee_pose\": [0.3004709482192993, -0.35229986906051636, 0.921500027179718, 0.7069999575614929, -4.327419134142474e-08, -6.000607299938565e-08, 0.7072135210037231]}}"}, {"type": "image_attachment", "attachment_index": 1, "original_detail": "original"}, {"type": "input_text", "text": "<OBSERVATION_END step=\"0\"/>"}]}, {"type": "function_call", "name": "act", "call_id": "act-b1056c04ce714cda83e6bfecd24d223a", "arguments": "{\"actions\": [[0.0015, 0.003, 0.002, -0.04, 0.04, -0.04, 1, 0, 0, 0, 0, 0, 0, 1], [0.0015, 0.003, 0.002, -0.04, 0.04, -0.04, 1, 0, 0, 0, 0, 0, 0, 1], [0.0015, 0.003, 0.002, -0.04, 0.04, -0.04, 1, 0, 0, 0, 0, 0, 0, 1], [0.0015, 0.003, 0.002, -0.04, 0.04, -0.04, 1, 0, 0, 0, 0, 0, 0, 1], [0.0015, 0.003, 0.002, -0.04, 0.04, -0.04, 1, 0, 0, 0, 0, 0, 0, 1], [0.0015, 0.003, 0.002, -0.04, 0.04, -0.04, 1, 0, 0, 0, 0, 0, 0, 1], [0.0015, 0.003, 0.002, -0.04, 0.04, -0.04, 1, 0, 0, 0, 0, 0, 0, 1], [0.0015, 0.003, 0.002, -0.04, 0.04, -0.04, 1, 0, 0, 0, 0, 0, 0, 1], [0.0015, 0.003, 0.002, -0.04, 0.04, -0.04, 1, 0, 0, 0, 0, 0, 0, 1], [0.0015, 0.003, 0.002, -0.04, 0.04, -0.04, 1, 0, 0, 0, 0, 0, 0, 1]], \"execution_note\": \"Begin approaching the set square\\u2019s left end with the left gripper open, gradually orienting downward above the table. Keep the right arm stationary; grasp clearance remains uncertain.\"}"}, {"type": "function_call_output", "call_id": "act-b1056c04ce714cda83e6bfecd24d223a", "output": "{\"executed_step_interval\": [0, 10], \"predicted_steps\": 10, \"dispatched_steps\": 10, \"executed_steps\": 10, \"unexecuted_steps\": 0, \"executed_prediction_indices_inclusive\": [0, 9], \"executed_command_ledger_sha256\": \"9ab7fa1b878dba307cc0abb126f53866d6408205c78089b560155d76abca93b4\", \"last_submitted_command\": {\"left_ee_pose\": [-0.2845289707183838, -0.3222999572753906, 0.9414997696876526, 0.8036333322525024, 4.18071067542769e-05, 0.27721962332725525, 0.5266144871711731], \"left_ee_joint_state\": [1.0], \"right_ee_pose\": [0.3004709482192993, -0.35229986906051636, 0.921500027179718, 0.7070000171661377, -4.327419489413842e-08, -6.000608010481301e-08, 0.7072135806083679], \"right_ee_joint_state\": [1.0]}, \"latest_tracking\": {\"left\": {\"position_error_m\": 0.0005175908934946521, \"orientation_error_rad\": 0.009989872608381224}, \"right\": {\"position_error_m\": 2.8223428699037218e-05, \"orientation_error_rad\": 0.00030177172405926236}}, \"controller_events\": [], \"sampled_steps\": [10], \"terminal\": false, \"success\": \"not supplied to policy; infer progress from RGB only\"}"}, {"role": "user", "content": [{"type": "input_text", "text": "{\"observation_step\": 10, \"robot_state\": {\"left_arm_joint_state\": [-0.062215279787778854, 0.5246520638465881, 0.24756667017936707, -0.19188548624515533, 0.23804603517055511, 0.4471578598022461], \"left_ee_joint_state\": [0.9999999403953552], \"left_ee_pose\": [-0.28476595878601074, -0.3226848840713501, 0.9412476420402527, 0.802804172039032, -0.0001088881617761217, 0.27348461747169495, 0.5298221111297607], \"right_arm_joint_state\": [0.00028279327671043575, -3.247600375289039e-07, 7.937551060877013e-08, -3.831745232218964e-07, -1.899493690871168e-05, -1.4712188090015843e-07], \"right_ee_joint_state\": [0.9999999403953552], \"right_ee_pose\": [0.30044272541999817, -0.35229969024658203, 0.9214999675750732, 0.706893265247345, -1.4518835200760805e-07, 1.0947035633535052e-07, 0.7073202133178711]}}"}, {"type": "image_attachment", "attachment_index": 2, "original_detail": "original"}, {"type": "input_text", "text": "<OBSERVATION_END step=\"10\"/>"}]}, {"role": "user", "content": [{"type": "input_text", "text": "<TRAJECTORY_GAP>{\"source\":\"LIVE\",\"reason\":\"compressed_history\",\"omitted_action_interval\":[10,20],\"interval_convention\":\"[start,end)\",\"notice\":\"Intermediate actions and observations are not shown. Do not infer continuity or task success across this gap.\",\"summary\":{\"chunks\":[{\"action_interval\":[10,20],\"execution\":{\"executed_steps\":10,\"predicted_steps\":10,\"discarded_prediction_steps\":0,\"execution_note\":\"Advance the open left gripper toward the set square’s left end while continuing its downward orientation at the current EE height. Keep the right arm stationary; grasp clearance remains uncertain.\",\"controller_interrupted\":false}}]},\"summary_scope\":\"Reported action intent or execution metadata; not verified visual outcome or task success.\"}</TRAJECTORY_GAP>"}]}, {"role": "user", "content": [{"type": "input_text", "text": "{\"observation_step\": 20, \"robot_state\": {\"left_arm_joint_state\": [-0.037244513630867004, 1.0472350120544434, 0.5395379066467285, -0.5390617251396179, 0.285196989774704, 1.0224472284317017], \"left_ee_joint_state\": [0.9999999403953552], \"left_ee_pose\": [-0.28481751680374146, -0.27330759167671204, 0.9412504434585571, 0.8058810234069824, -0.00021092155657242984, 0.5154054760932922, 0.2913980484008789], \"right_arm_joint_state\": [0.0005661488976329565, 4.032235949580354e-07, -7.087810871553302e-08, 1.1414694967015748e-07, -3.7411100493045524e-05, -5.221787446885173e-08], \"right_ee_joint_state\": [0.9999999403953552], \"right_ee_pose\": [0.3004145324230194, -0.35229960083961487, 0.9214999079704285, 0.7067866921424866, -1.0567999453314769e-07, 1.4152672633827024e-07, 0.7074267268180847]}}"}, {"type": "image_attachment", "attachment_index": 3, "original_detail": "original"}, {"type": "input_text", "text": "<OBSERVATION_END step=\"20\"/>"}]}, {"type": "function_call", "name": "act", "call_id": "act-1cfe80a45c0741a5a91043efe8b3b2f9", "arguments": "{\"actions\": [[0, 0.005, -0.002, -0.04, 0.04, -0.04, 1, 0, 0, 0, 0, 0, 0, 1], [0, 0.005, -0.002, -0.04, 0.04, -0.04, 1, 0, 0, 0, 0, 0, 0, 1], [0, 0.005, -0.002, -0.04, 0.04, -0.04, 1, 0, 0, 0, 0, 0, 0, 1], [0, 0.005, -0.002, -0.04, 0.04, -0.04, 1, 0, 0, 0, 0, 0, 0, 1], [0, 0.005, -0.002, -0.04, 0.04, -0.04, 1, 0, 0, 0, 0, 0, 0, 1], [0, 0.005, -0.002, -0.04, 0.04, -0.04, 1, 0, 0, 0, 0, 0, 0, 1], [0, 0.005, -0.002, -0.04, 0.04, -0.04, 1, 0, 0, 0, 0, 0, 0, 1], [0, 0.005, -0.002, -0.04, 0.04, -0.04, 1, 0, 0, 0, 0, 0, 0, 1], [0, 0.005, -0.002, -0.04, 0.04, -0.04, 1, 0, 0, 0, 0, 0, 0, 1], [0, 0.005, -0.002, -0.04, 0.04, -0.04, 1, 0, 0, 0, 0, 0, 0, 1]], \"execution_note\": \"Continue orienting the open left gripper downward and approach the set square\\u2019s left end with a slight descent. Keep the right arm stationary; grasp clearance remains uncertain.\"}"}, {"type": "function_call_output", "call_id": "act-1cfe80a45c0741a5a91043efe8b3b2f9", "output": "{\"executed_step_interval\": [20, 30], \"predicted_steps\": 10, \"dispatched_steps\": 10, \"executed_steps\": 10, \"unexecuted_steps\": 0, \"executed_prediction_indices_inclusive\": [0, 9], \"executed_command_ledger_sha256\": \"36d4b70a1494b24ff68f3e56b0160b7b186c4052bc82ceef2f2062973549ce11\", \"last_submitted_command\": {\"left_ee_pose\": [-0.28481751680374146, -0.22330763936042786, 0.9212507009506226, 0.7140576243400574, -1.754531876940746e-05, 0.699923574924469, 0.015125880017876625], \"left_ee_joint_state\": [1.0], \"right_ee_pose\": [0.3004145324230194, -0.35229960083961487, 0.9214999079704285, 0.7067866921424866, -1.0567999453314769e-07, 1.4152672633827024e-07, 0.7074267268180847], \"right_ee_joint_state\": [1.0]}, \"latest_tracking\": {\"left\": {\"position_error_m\": 0.00306759662717892, \"orientation_error_rad\": 0.01932758062002633}, \"right\": {\"position_error_m\": 2.8163510023097233e-05, \"orientation_error_rad\": 0.00030151893894401333}}, \"controller_events\": [], \"sampled_steps\": [30], \"terminal\": false, \"success\": \"not supplied to policy; infer progress from RGB only\"}"}, {"role": "user", "content": [{"type": "input_text", "text": "{\"observation_step\": 30, \"robot_state\": {\"left_arm_joint_state\": [-0.06533029675483704, 1.4815492630004883, 0.8141482472419739, -0.8651058673858643, 0.029124364256858826, 1.4795818328857422], \"left_ee_joint_state\": [0.9999999403953552], \"left_ee_pose\": [-0.283890038728714, -0.22330433130264282, 0.9241747260093689, 0.7181636095046997, 0.0036322360392659903, 0.6955247521400452, 0.02174845151603222], \"right_arm_joint_state\": [0.0008493257919326425, -1.0175202902473757e-07, -1.7077302061352384e-07, -2.8240532401468954e-07, -5.5584685469511896e-05, 4.9015625336323865e-08], \"right_ee_joint_state\": [0.9999999403953552], \"right_ee_pose\": [0.30038636922836304, -0.3522994816303253, 0.9214999675750732, 0.7066799998283386, -3.6230705546813624e-08, -5.379817480388738e-08, 0.7075332403182983]}}"}, {"type": "image_attachment", "attachment_index": 4, "original_detail": "original"}, {"type": "input_text", "text": "<OBSERVATION_END step=\"30\"/>"}]}]}
```

</details>

<details>
<summary>Codex 输出约束与完整模型输出</summary>

输出约束：

```json
{
  "type": "object",
  "additionalProperties": false,
  "properties": {
    "actions": {
      "type": "array",
      "minItems": 10,
      "maxItems": 10,
      "items": {
        "type": "array",
        "minItems": 14,
        "maxItems": 14,
        "items": {
          "type": "number"
        }
      }
    },
    "execution_note": {
      "type": "string",
      "maxLength": 400
    }
  },
  "required": ["actions", "execution_note"]
}
```

模型实际返回的动作 JSON：

```json
{
  "actions": [
    [0, 0, -0.0015, -0.00718, 0.006405, -0.005125, 1, 0, 0, 0, 0, 0, 0, 1],
    [0, 0, -0.0015, -0.00718, 0.006405, -0.005125, 1, 0, 0, 0, 0, 0, 0, 1],
    [0, 0, -0.0015, -0.00718, 0.006405, -0.005125, 1, 0, 0, 0, 0, 0, 0, 1],
    [0, 0, -0.0015, -0.00718, 0.006405, -0.005125, 1, 0, 0, 0, 0, 0, 0, 1],
    [0, 0, -0.0015, -0.00718, 0.006405, -0.005125, 1, 0, 0, 0, 0, 0, 0, 1],
    [0, 0, 0, 0, 0, 0, 0.6, 0, 0, 0, 0, 0, 0, 1],
    [0, 0, 0, 0, 0, 0, 0.2, 0, 0, 0, 0, 0, 0, 1],
    [0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 1],
    [0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 1],
    [0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 1]
  ],
  "execution_note": "Finish orienting the left gripper downward, descend slightly around the set square’s left end, then close to attempt a grasp. Keep the right arm stationary; retention remains unverified."
}
```

OpenRSI 适配器封装后的响应（阅读视图）：

```json
{
  "id": "codex-073bed13123d445a84e1895dd1bc551a",
  "status": "completed",
  "output": [
    {
      "type": "function_call",
      "name": "act",
      "call_id": "act-c20813b6a42a422d9f409ea79a52bf03",
      "arguments": {
        "actions": [
          [0, 0, -0.0015, -0.00718, 0.006405, -0.005125, 1, 0, 0, 0, 0, 0, 0, 1],
          [0, 0, -0.0015, -0.00718, 0.006405, -0.005125, 1, 0, 0, 0, 0, 0, 0, 1],
          [0, 0, -0.0015, -0.00718, 0.006405, -0.005125, 1, 0, 0, 0, 0, 0, 0, 1],
          [0, 0, -0.0015, -0.00718, 0.006405, -0.005125, 1, 0, 0, 0, 0, 0, 0, 1],
          [0, 0, -0.0015, -0.00718, 0.006405, -0.005125, 1, 0, 0, 0, 0, 0, 0, 1],
          [0, 0, 0, 0, 0, 0, 0.6, 0, 0, 0, 0, 0, 0, 1],
          [0, 0, 0, 0, 0, 0, 0.2, 0, 0, 0, 0, 0, 0, 1],
          [0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 1],
          [0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 1],
          [0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 1]
        ],
        "execution_note": "Finish orienting the left gripper downward, descend slightly around the set square’s left end, then close to attempt a grasp. Keep the right arm stationary; retention remains unverified."
      }
    }
  ],
  "usage": {
    "input_tokens": 24367,
    "output_tokens": 4232,
    "input_tokens_details": {
      "cached_tokens": 0
    }
  }
}
```

</details>

## 真实采样记录

<details>
<summary>第 3、4 轮 context_window 记录</summary>

```json
[
  {
    "turn": 3,
    "mode": "anchored_chunks",
    "anchor_steps": [0, 25, 50, 75, 100, 125, 150],
    "captured_chunks": 2,
    "retained_chunks": 2,
    "omitted_chunks": 0,
    "captured_through_step": 20,
    "retained_intervals": [
      [0, 10],
      [10, 20]
    ],
    "fixed_chunks": 1,
    "latest_interval": [10, 20],
    "retain_latest": true,
    "max_retained_chunks": 8,
    "anchors_local_only": [0, 25, 50, 75, 100, 125, 150],
    "fixed_train_prefix_unchanged": true,
    "local_archive_unchanged": true
  },
  {
    "turn": 4,
    "mode": "anchored_chunks",
    "anchor_steps": [0, 25, 50, 75, 100, 125, 150],
    "captured_chunks": 3,
    "retained_chunks": 2,
    "omitted_chunks": 1,
    "captured_through_step": 30,
    "retained_intervals": [
      [0, 10],
      [20, 30]
    ],
    "fixed_chunks": 2,
    "latest_interval": [20, 30],
    "retain_latest": true,
    "max_retained_chunks": 8,
    "anchors_local_only": [0, 25, 50, 75, 100, 125, 150],
    "fixed_train_prefix_unchanged": true,
    "local_archive_unchanged": true
  }
]
```

</details>

## 数据来源

本地运行目录（不随文档发布）：

```text
runs/memory-gap-smoke/20261102_105210/retry2/
```

本页的第 20、30 步请求分别来自 `case/before/request.readable.json` 与 `case/after/request.readable.json`；实际提示、输出约束与动作 JSON 来自对应 `codex/` 目录，封装响应来自 `response.original.json`，选择结果来自 `case/summary.json`。原始含图片请求及运行存档仍保留在本地。
