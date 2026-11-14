# LIBERO-PRO：沙拉酱入篮

本文记录当时显式使用参考经验的历史实验。当前默认配置从 `data/memory/libero-local` 空库开始，提示模板也已去除历史解法；若复做下述对照，需要明确将 `experience.root` 改为下载的参考库路径。旧结果不能归于当前无先验默认配置。

OpenRSI 已完成一条真实成功轨迹：`libero_object_swap / task 2 / seed 0`，任务语言为 **Pick the salad dressing and place it in the basket**。仿真器在第 **316 个动作步**返回 `terminated=true`、`truncated=false`。只有一个 episode，没有重置或重新尝试。

视频：全局相机 + 腕部相机（本地历史产物：`runs/libero-pro-reference-20261102/object-swap-task2-seed0/trajectory.mp4`） · 关键帧（本地历史产物：`runs/libero-pro-reference-20261102/object-swap-task2-seed0/keyframes.jpg`） · 原生评分（本地历史产物：`runs/libero-pro-reference-20261102/object-swap-task2-seed0/benchmark-result.json`）

视频包含初始状态和每个实际动作步，按 20 fps 导出；不包含 LLM 等待时间。图片和视频保存在本机 `runs/`，不会随源码自动上传。

## 使用了什么

| 部分 | 本次配置 |
| --- | --- |
| 执行框架 | OpenRSI 通用 `agent`、services、memory 与 benchmark 接口 |
| 规划 | 本机 Codex 原生持久工具会话，`gpt-6-astra / low` |
| VLA | 官方 `RLinf/RLinf-Pi05-LIBERO-130-fullshot-SFT`；每次执行 5 步、5 次去噪 |
| 记忆 | 官方 `RLinf/RPent-memory` 中 `libero/GPT_6_astra_low/`，318 个文件，只读使用 |
| 仿真 | Python 3.11、MuJoCo 3.3.0、robosuite 1.5.2、LIBERO-PRO `rpent` 分支固定提交、RLinf `release/v0.4` 固定提交 |
| 感知 | 全局及腕部 RGB、深度与标定；本条轨迹由 LLM 选择像素后反投影 |
| SAM3 | 已接入文字/点提示、掩码三维中位数和叠加图；本条轨迹未调用 `segment`，另外两项真实模型检查均通过 |

参考配置来自 [RPent 官方 LIBERO 文档](https://rpent.readthedocs.io/en/latest/rst_source/simulators/libero.html)。[模型权重](https://huggingface.co/RLinf/RLinf-Pi05-LIBERO-130-fullshot-SFT)固定 revision `6222623f635769bfc73c9472e29fab9b7fd8e027`；7,473,091,464 字节的 safetensors 已通过 SHA-256 校验。权重及经验库通过 `hf-mirror.com` 直连下载，忽略代理；部分 GitHub 源码直连超时后使用了现有代理。SAM3 和 tokenizer 复用了本机已有资产。

## 实际过程

模型先读索引、任务记忆、任务配方、任务族经验及三份全局经验，共 7 份文件；通过 12 次 `back_project` 测量目标和篮子。没有把仿真器中的物体真实坐标提供给 LLM。

| 实际动作步 | 调用 | 发生了什么 |
| --- | --- | --- |
| 0–40 | `move_to` | 移到篮子上方，使用腕部视角测量内腔底部 |
| 40–70 | `move_to` | 经中间点接近沙拉酱 |
| 70–93 | `move_to` | 到达目标上方，用腕部图像复核同一个绿盖瓶 |
| 93–133 | `pi0_pick` | Pi0.5 执行 8 个 chunk，共 40 步；抓取启发式没有确认成功 |
| 133–143 | `set_gripper` | LLM 查看图像后补充闭合夹爪 |
| 143–199 | `move_to` | 保持夹爪闭合，提起目标；模型确认瓶子跟随且原位置空出 |
| 199–248 | `move_to` | 携物经中间点搬运 |
| 248–307 | `move_to` | 到达实测篮子内腔上方 |
| 307–316 | `release` | 释放后原生任务判定成功，立即停止剩余动作 |

总计 **32 次工具调用、316 个物理动作步**。只读工具不增加物理步数。记忆库运行前后的快照一致。

这是“LLM 读取经验并规划 → 委托 VLA 抓取 → 根据图像调整 → 原语搬运与释放”的混合流程。它验证了这条方法链路；没有用一条成功轨迹替代全任务、多种子成功率评测。本次 seed 0 在官方经验库中已有成功记录，因此也不属于未见 seed 的泛化实验。

## 在本机重新运行

从项目根目录执行；使用新的输出目录：

```bash
.venvs/libero-pro/bin/python -m openrsi agent \
  --config openrsi/config/experiments/native_tool_libero.yaml \
  --output runs/libero-pro-new-run --dry-run

MUJOCO_GL=egl PYOPENGL_PLATFORM=egl \
  .venvs/libero-pro/bin/python -m openrsi agent \
  --config openrsi/config/experiments/native_tool_libero.yaml \
  --output runs/libero-pro-new-run
```

[实验 YAML](../openrsi/config/experiments/native_tool_libero.yaml)配置任务、模型进程、技能参数和预算；[提示词](../openrsi/config/prompts/libero_hybrid_evaluation.md)单独保存。`low` 与本次官方经验配置一致，可在 YAML 中调整。SAM3 和 Pi0.5 使用独立服务进程，可共用 `.venvs/libero-policy` 的软件环境。模型输出具有随机性，再次运行不保证得到相同动作序列。

新机器准备步骤：

1. 按 [LIBERO 源码清单](../environment/libero-reference-sources.json)和 [模型源码清单](../environment/model-sources.json)检出 LIBERO、LIBERO-PRO、RLinf、OpenPI、SAM3 的固定版本。
2. 创建 Python 3.11 环境 `.venvs/libero-pro`、`.venvs/libero-policy`、`.venvs/planner`。前两者的完整版本记录为 [benchmark 锁定清单](../environment/libero-pro-resolved.txt)、[policy 锁定清单](../environment/libero-policy-resolved.txt)；主要直接依赖也保存在相应 `*-requirements.in`。本机 policy 环境复用了已有依赖的独立副本，再切换到固定 RLinf release，没有改动旧 RoboDojo 环境。
3. 安装、下载并登录本机 Codex：

```bash
# 清单内的相对路径要求从项目根目录运行。
env -u HTTP_PROXY -u HTTPS_PROXY -u ALL_PROXY -u http_proxy -u https_proxy -u all_proxy \
  uv pip install --python .venvs/libero-pro/bin/python --no-deps \
  --index-url https://pypi.tuna.tsinghua.edu.cn/simple -r environment/libero-pro-resolved.txt
env -u HTTP_PROXY -u HTTPS_PROXY -u ALL_PROXY -u http_proxy -u https_proxy -u all_proxy \
  uv pip install --python .venvs/libero-policy/bin/python --no-deps \
  --index-url https://pypi.tuna.tsinghua.edu.cn/simple -r environment/libero-policy-resolved.txt
uv pip install --python .venvs/planner/bin/python -r environment/native-planner-requirements.in

python -m openrsi assets download --manifest openrsi/config/assets/libero_pi05.json \
  --destination . --receipt runs/libero-policy-assets.json
python -m openrsi assets download --manifest openrsi/config/assets/libero_reference_memory.json \
  --destination . --receipt runs/libero-memory-assets.json
python -m openrsi assets download --manifest openrsi/config/assets/libero_perception_tokenizer.json \
  --destination . --receipt runs/libero-perception-assets.json
```

下载命令默认不使用环境代理；已存在且校验一致的文件直接复用。LIBERO-PRO 的场景资产随固定源码取得，不需要训练数据集或 checkpoint 的 optimizer 文件。

## 实现位置与证据

| 内容 | 位置 |
| --- | --- |
| 仿真生命周期、固定 task/seed、原生图像 | [libero.py](../openrsi/integrations/benchmarks/libero.py) |
| 公共观测、动作回执、真实评分 | [LIBERO codec](../openrsi/integrations/benchmarks/codecs/libero.py) |
| OSC 移动、旋转、夹爪；深度投影 | [控制原语](../openrsi/integrations/benchmarks/control/libero.py)、[服务桥接](../openrsi/integrations/benchmarks/control/libero_bridge.py) |
| 官方 Pi0.5 的 8 维状态与 7 维动作适配 | [pi05_libero.py](../openrsi/integrations/models/pi05_libero.py) |
| 可配置的抓取/接触技能、SAM3 调用 | [policy_skill.py](../openrsi/execution/skills/policy.py)、[perception_tools.py](../openrsi/orchestration/assembly/perception.py) |
| 模型实际请求、全部工具调用与反馈 | native-session（本地历史产物：`runs/libero-pro-reference-20261102/object-swap-task2-seed0/native-session`） |
| 每一步的动作、观测、终止标记 | environment-trace.json（本地历史产物：`runs/libero-pro-reference-20261102/object-swap-task2-seed0/environment-trace.json`） |
| 32 次工具调用及对应物理步数 | tool-sequence.json（本地历史产物：`runs/libero-pro-reference-20261102/object-swap-task2-seed0/tool-sequence.json`） |
| 读取了哪些记忆、前后快照 | experience.json（本地历史产物：`runs/libero-pro-reference-20261102/object-swap-task2-seed0/experience.json`） |
| 汇总验证 | validation.json（本地历史产物：`runs/libero-pro-reference-20261102/validation.json`） |

OpenRSI 不导入或运行 RPent 框架。参考原语和提示词保留 Apache-2.0 来源声明；第三方只提供 benchmark、模型及 SDK。Pi0.5 图像保持训练要求的 180° 旋转；展示和深度投影使用标定方向，两者在适配边界转换。

当前 OpenRSI 在原生环境终止时立即结束 agent，所以这条轨迹未继续让 LLM 写 audit/调用 finish；`benchmark-result.json` 和 `environment-trace.json` 保存的是 runtime 获取的原生结果。`result.json` 仅表示 agent 停止原因。单像素反投影已实跑，区域窗口反投影尚未提供。经验生成、发布与冻结计划重放此前在 RoboDojo 验证，本次 LIBERO-PRO 验证范围是固定经验库的单次评测闭环。

最终检查：354 项测试、6 项子测试通过；本次修改的 Python 文件静态检查通过。最终 YAML 的 dry-run 通过，外置提示词与成功轨迹的实际模型请求逐字一致。视频核对为 317 帧（初始帧 + 316 个动作步），15.85 秒。
