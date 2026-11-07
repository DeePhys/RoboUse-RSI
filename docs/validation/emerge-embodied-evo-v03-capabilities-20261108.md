# EMERGE / EmbodiedEvo v0.3 补充实现与能力验收

本报告接续[初始检查点](emerge-embodied-evo-v03-20261108.md)。分支为
`user/fyhong/emerge-embodiedevo-v03`，基于 main
`c5a0c84a05e576cf84e8ece51c1d9fa43ec840ab`。本轮只作本地提交，没有 push 或 PR。
原始任务记录、失败诊断和后续修复均保留；修复后的派生数据另存，不覆盖旧证据。

本轮先验收功能，不开展 Generalization track 的 12 任务 × 5–10 次效果评测。
跨模型 A→B 对照按用户要求等待模型 B。真实仿真使用 5090 上的 Isaac Sim 5.1 / RoboDojo，
真实模型请求通过本机现有 Astra relay；替身测试、真实执行与任务成功分别记录。

## 机制映射与复用

| 上游机制 | v0.3 已有能力 | 本轮补齐 | 主要新增/修改文件 | 验证 |
| --- | --- | --- | --- | --- |
| EMERGE 主代理、计划、验证与恢复 | Agent、工具注册、Verified workflow、通用 PlanStack | 对象/变化/条件计划、已完成前缀、恢复栈、实际前/中/后验证 | `components/{agent,planning,detection}/emerge.py`、`methods/workflows/emerge.py`、`runtime/emerge.py` | 独立契约测试；UI 原生微目标、负例和恢复 |
| 专家与感知 | 模型角色、SAM3、空间工具服务 | 独立等待式感知/验证上下文、精简返回、query/像素/空间来源 | `components/perception/emerge.py`、`runtime/emerge_perception.py`、`integrations/models/sam3_transformers.py` | 真 SAM3、RGB-D 空间替代、输入/返回/计划追溯 |
| Operational / Evaluation Skills | 工具、策略委托、执行记录 | 摘要→详细说明→执行权限；每段控制的监控回调 | `runtime/capability_execution.py`、`runtime/perception_tools.py` | 模式拒绝测试、真实 Pi0.5 及中断控制段 |
| 长上下文 | 完整/近期记忆选择 | 当轮 HISTORY/MEMORY、带来源步数的最新事实、整理解耦 | EMERGE 独立组件文件 | 实际整理触发；过期事实/新 episode 契约测试 |
| Cosmos Imagination Skills | 通用候选/预测接口 | 未冒充原生 Cosmos；当前显式拒绝未绑定配置 | 配置检查及说明 | 有效 HF token 仍返回 GatedRepo；未验收 |
| Evo 持久代码/现场反馈 | 沙箱 cell kernel、原生观测与控制、经验 workspace | 版本化 solution、累计提交/时间、同场景刚体 reset/动作额度 | `runtime/code_session.py`、`integrations/benchmarks/codecs/robodojo_playground.py` | 代码错误后继续、原生 reset、预算与关闭 |
| Skills/Lessons 冻结与新 Test | workspace snapshot、只读访问、独立 worker | 知识版本、每次决策保留固定经验、公开练习历史校验与输入 | `components/memory/workspace.py`、`analysis/embodied_evo_history.py` | 独立 Test、哈希/权限、配对经验条件 |
| UI 与训练数据 | 内置 UI、统一记录、ShareGPT / LeRobot 导出 | 可选有限任务启动、实际方法状态、结构化工具回复的 instruction 导出 | UI/runtime launcher、`runtime/datasets/{instructions,dialogues}.py` | 浏览器启动/截图；官方 LeRobot 逐帧读回 |

方法实现没有增加 `core` 契约。已有模型、Agent、工具和 benchmark 接口承担注入职责。
上游专业代理迁为独立角色调用；解析原语和 VLA 使用 OpenRSI 工具；Evaluation 迁为无工具
验证角色。感知采用 SAM3 + 公开 RGB-D back-project，明确替代 VGGT；没有运行 VGGT。
Cosmos 未来画面/候选评分及非阻塞并行专家不在已实现覆盖内。

## 验收表

“功能通过”只指所列场景和预算中的机制；不等于叠碗等完整任务成功。
EMERGE 恢复使用有明确容差的腕关节微目标，以便真实注入和识别失败，未宣称完成叠碗。

| 方案 / 能力 | 结果与边界 | 真实证据 |
| --- | --- | --- |
| EMERGE：计划与验证推进 | 功能通过。工具成功而目标未达时保持未完成；PLAN 对象/变化/条件和 UI 共用状态 | `emerge-full-ui-v5/v6`；v6 两个微步骤最终 verified completed |
| EMERGE：局部恢复 | 功能通过。已完成步骤保留，诊断→入栈→实际纠正→退栈→父步骤重验；重复失败可修订未完成部分 | v6 四次实际控制；v5 计划修订，所有历史保留 |
| EMERGE：专家委托 | 等待式委托通过。真实独立验证和感知输入/返回保存；子上下文不合并入主历史 | v5 感知及 v5/v6 pre/during/post；不宣称并行 |
| EMERGE：前/中/后检查 | 功能通过。前提失败执行 0/1；监控失败的两动作段只执行 1/2；目标未达不推进 | `emerge-pre-during-ui` 与 v5/v6；负例最终 recovery_budget 用尽，任务失败保留 |
| EMERGE：上下文与现场事实 | 原生整理通过；旧值拒绝和 episode 清空由契约测试覆盖 | v6 整理阈值 4；HISTORY/MEMORY、当前计划/栈/事实输入 |
| EMERGE：Cosmos 候选想象 | 未验收。有效 token 的基座和 tokenizer 访问仍为 403 GatedRepo | `hf-access-check.json`、`hf-auth-diagnostic.json`；未用通用接口替代结论 |
| EMERGE：逐步工具读取/模式 | 功能通过。规划时没有动作 schema/权限，读完整说明并切换执行后才允许控制 | v5/v6 模式与文档事件；权限负例测试 |
| EMERGE：物体与空间感知 | 替代实现通过：真实 SAM3→像素/掩码→RGB-D 反投影→独立摘要→计划对象 query 引用 | v5 两次测量；非 VGGT、非视觉抓取成功；低置信度和颜色不确定性保留 |
| Evo：改程序→执行→新反馈 | 功能通过。真实动作后故意抛错，变量/函数和已执行动作保留，后续 cell 用新观测继续 | `evo-source-same-ui` 第一 cell 3 控制后 ValueError，第二 cell 断言并继续 |
| Evo：同场景 reset 与额度 | 原生 reset 与累计预算通过；补充位移/恢复证据见下文 | `evo-reset-acceptance-v3`；提交/时间不重置，动作额度恢复 |
| Evo：可执行 Skill / Lesson | 接口与版本/冻结通过。精确已执行 helper 可加载调用；操控假设明确标为未验证 | 三个 source 的 Skills/Lessons、`.versions` 和冻结记录 |
| Evo：冻结经验与隔离 Test | 原生独立 Test 通过。同冻结来源，独立代理/worker/工作区/仿真；显式固定输入且哈希不变 | 10 个匹配 Test；reset/跨目录拒绝补充证据见下文 |
| Evo：跨模型迁移 | 用户明确暂缓；没有模型 B 的三组结果 | 不把单模型加载称为跨模型验收 |
| Evo：跨任务/错配经验 | 匹配场景功能对照已执行；成绩与成本见下文。不据小样本宣称迁移收益 | 来源 stack_bowls / stack_blocks / insert_key；接收任务 stack_bowls，另有无经验组 |
| Evo：提炼经验 vs 整段练习 | 同源、同接收模型、匹配场景和预算的对照已执行；报告实际 input/total token | same source 的冻结 Skills+Lessons 对比按序程序/公开反馈，含 cell 边界图像 |
| Evo：失败任务保留成功局部操作 | 尚不能按严格物体操作标准通过；执行 helper 不是成功抓取。补充有限尝试结果见下文 | 已保留真实尝试及诚实 Lesson；不把机器人自身位移改称物体搬运 |

## 原生运行与经验对照

5090 根目录：`/home/ubuntu/fyhong/openrsi_v03_validation`，下文路径相对此目录。
所有新实验均通过内置 UI 的配置选择与 Start 启动，Playwright 仅操作该 UI 和截图。
最早的 reset 诊断和初始检查点由 CLI 启动，明确保留此区别。

| 回合组 | 用途 | 实际控制 / LLM 调用 | 原生任务结果 |
| --- | --- | --- | --- |
| `emerge-full-ui-v5` | SAM3、空间替代、计划、精确容差失败/修订 | 4 / 31 | false |
| `emerge-full-ui-v6` | 固定目标、局部恢复、父步骤继续、整理 | 4 / 21 | false；两个微目标通过 |
| `emerge-pre-during-ui` | 前提阻断、执行中异常立即停段 | 3 / 22 | false；recovery_budget 用尽 |
| `emerge-pi05-ui` | 实际指定 Pi0.5 权重委托 | 2 / 4 | false；接口和 instruction 链通过 |
| `evo-source-same-ui` | 同任务 Playground、错误后继续、冻结 A | 45 / 8 | false；抓取未验证 |
| `evo-source-related-ui` | stack_blocks 来源 | 53 / 12 | false；局部物体成功未验证 |
| `evo-source-mismatched-ui` | insert_key 来源 | 31 / 8 | false |
| `evo-reset-displacement-ui` | 实际位移后同场景 reset | 2 / 3 | false；reset/预算通过 |
| `evo-local-object-attempt-ui` | 追加局部物体操作尝试、保存负面经验 | 66 / 11 | false；未验证物体成功 |

Test 固定目标 `stack_bowls / seed 2`，官方 layout 1 和 2；探索均为 layout 0。
五条件为 same、related、mismatched、none、history，每条件两个新 Test。
统一上限 80 原生控制、4 code submissions、600 秒、6 模型请求/决策和 5 工具调用。
工具/决策预算可能先耗尽，实际未用完原生动作预算的情况保留在结果中。
无目标场景额外探索；Test 的控制程序修订属于当轮执行，不写回冻结经验。

| 条件 | layout | 实际控制 | 任务成功 | 输入 token | 总 token |
| --- | ---: | ---: | --- | ---: | ---: |
| same | 1 | 28 | false | 134,852 | 137,867 |
| related | 1 | 29 | false | 149,861 | 154,151 |
| mismatched | 1 | 32 | false | 149,246 | 154,378 |
| none | 1 | 4 | false | 113,017 | 116,998 |
| history | 1 | 3 | false | 211,712 | 213,579 |
| same | 2 | 48 | false | 160,878 | 164,356 |
| related | 2 | 32 | false | 156,621 | 160,256 |
| mismatched | 2 | 48 | false | 166,353 | 170,827 |
| none | 2 | 3 | false | 109,718 | 113,303 |
| history | 2 | 2 | false | 211,269 | 212,858 |

10/10 已结束，冻结文件前后校验不变，全部 worker 已关闭，Test reset 次数均为 0；
模型输入未发现 depth、物体真值或相机标定字段。每回合 6 次实际模型调用，无缺失 usage。
所有回合原生任务结果均为 false；8 回合因 tool_budget 结束，2 回合主动 finish。这组短对照没有建立迁移或成功率收益。

同源提炼组两场景合计输入 295,730 / 总计 302,223 token；
整段公开练习组为输入 422,981 / 总计 426,437 token。
此处只比较本次实际 token 消耗；不能将全失败的小样本写成提炼提高任务成功率。

完整机器可读对照：`worklogs/paired-evo-plan.json`、`paired-evo-results.json`、
`paired-layout-assets.json`。source 函数与 Test 加载文本的 AST 比对、实际代码调用、
模型输入冻结摘要、禁止观测字段、关闭状态及前后哈希均有审计。
这里的调用文本/AST 证明加载与代码调用，不能单独证明物理抓取成功。

模型标识为 relay 配置的 `gpt-6-astra / high`；实际使用本机官方 Codex CLI 传输。
relay 未给出独立 `actual_model` 字段，因此不额外推断服务端模型版本。
token 指标来自每次 CLI 运行的 usage（含 CLI 包装上下文），按 operation 去重，
不是 API 发票成本；规范化 VLM 样本与本机原始 relay receipt 都保存。

追加的 `evo-reset-displacement-ui` 先将腕关节实际移动 `0.017450122 rad`，再 reset：
相对初始关节数组的最大误差为 0，变量/helper 保留；累计控制 1→2、提交累计为 2、
reset 计数 1，时间没有续期。相机初始/重置 RGB 差异和预算完整值在
`worklogs/physical-reset-proof.json`，截图在 `worklogs/ui-boundaries/`。

权限探针 `evo-test-boundaries-ui` 第一份代码因模型将多行程序放入单引号字符串而 SyntaxError，
执行了 0 控制；未计为权限通过，也没有修改其原始回答。重跑使用直接函数定义，避免嵌套
字符串；目标读取文件确实存在，是另一已完成 Test 的当轮 `workspace/solution.py`，
其路径和校验值单独记录，内容没有放入接收模型输入。
v2 已实际拒绝 reset，但探针误按 cell 内 `PermissionError` 捕获而提前结束；共享 kernel
将 host 错误包装为 `RobotError`，错误信息保留 PermissionError。这不是 reset 被放行。
v3 按现有错误契约捕获后继续检查文件读取和 Skill 调用；原失败版本均保留。

`evo-test-boundaries-v3-ui` 通过：实际 reset 被拒绝、另一个 Test 的真实控制文件读取被
workspace guard 拒绝；随后加载的 `move_relative` / `public_state` 与冻结源 AST 一致，
实际调用产生 1 次控制，reset 仍为 0，冻结和 peer 文件哈希均未变，worker 已关闭。
完整 stdout、调用记录和断言在 `worklogs/native-test-boundary-proof.json`，UI 截图在
`worklogs/ui-boundary-final/`。此 hold 只证明可执行 Skill 调用，不证明物体操作成功。

`evo-local-object-attempt-ui` 追加了 6 次代码提交、66 次实际控制，其中一次字符串语法错误
执行 0 控制，后续改正继续。实际保存并冻结了可执行控制程序与负面 Lesson，冻结内容摘要为
`065642ead8df824fe8121e0307a58beb081c4ffd30188eb67369d03c06435beb`。
公开反馈证明闭爪和腕部升高约 5.93 cm；相机前后对照没有建立物体抓取/抬升/搬运成功，
最终任务 false。因此“失败任务中的成功局部物体技能”仍未通过，不能用这份可执行程序
或机器人自身位移冒充。`worklogs/evo-local-object-contact-sheet.png` 保留原始相机对照。

## 三类训练数据及逐帧保存

原始记录保存每个实际控制及其动作前后 RGB/公开机器人状态，包含报错前和被监控中断前
已经执行的控制；reset 后分 scene segment，累计控制编号继续。三路相机、25 Hz，
关节动作维度 14，双臂 EE 动作维度 16；维度按各 segment 实际动作格式记录。
失败轨迹保留 `task_success=false`，不能直接当成功示范。

训练集合位于 `runs/datasets-synchronized/`。实际 LLM→Pi0.5 路径发现
`submit_decision` 包装未被 instruction 提取器识别，已修复为按规范化决策内容解析。
原始已发布集合保持原样，重导出在 `runs/datasets-instruction-fixed/`，派生 run 为
`runs/emerge-pi05-ui-reexport-v2/20261108-025805-s2`。
同一物理轨迹有 2 个普通 robot frame 和 2 个 robot_instruction frame；这是两个训练视图，
不是 4 次真实动作。数据关联实际 LLM 指令、policy prediction 和 execute；
子目标语义成功未验证，质量为 executed_not_semantically_verified，不能标为正例成功。

两次早期强制中断留下的完整原始 before/action/after 各 1 步，也单独恢复为官方 LeRobot
数据，位于 `runs/recovered-stopped-diagnostics/{emerge-full-acceptance,emerge-full-acceptance-v2}/robot/`。
原始回合文件哈希未变；派生副本标 interrupted、任务结果 unknown，质量为
`executed_control_prefix_without_finished_chunk`。没有补造 chunk 完成回执：标准完整 chunk
筛选会排除它们，因此它们作为明确标注的恢复数据保留，而非悄悄改变公共筛选策略。
完整恢复脚本与校验在 `worklogs/recover_stopped_control_prefixes.py` 和
`stopped-diagnostic-recovery-receipt.json`。原件的遗留 running 元数据保留用于审计；
查看派生副本可见明确的中断状态。强制终止后不能保证自动导出，需检查并恢复原始记录。

最终盘点按物理 run_id 去重：450 次实际控制对应 450 个普通 robot 训练帧，三路相机共
1,350 个训练视频帧，另保留原始动作后观测。2 个 robot_instruction 帧是同一轨迹的
另一训练视图。共 37 份运行记录变体、34 个回合身份（含零动作诊断），29 份非零控制
变体通过官方读取器和逐动作/视频检查；重导出与恢复副本未被重复计算成物理动作。
最终汇总在 `worklogs/final-capability-summary.json`，逐原件/派生关系在
`worklogs/all-native-records-inventory.json`。10 个配对 Test 共贡献 229 次实际控制。

`worklogs/capability-camera-checked-audit-all.json` 保存每个 segment 路径和计数。
官方 LeRobot 0.6.1 读回逐项核对 action 数值、累计 step、视频帧数/时间戳/频率和三相机
对应 raw RGB；视频为有损编码，像素比较使用明确的压缩容差，不声称逐字节相同。
另有 `pi05-instruction-reexport-receipt.json` 证明原始文件哈希未变及修复后 instruction 链。

## 环境、来源与限制

| 资源 | 固定版本 / 来源 |
| --- | --- |
| EMERGE-Policy | `d6d0a2e2016ce363be8a9c5352c849a161291aef` |
| EmbodiedEvo | `689a09b419d2555bf94f7345f58c62969a43739e` |
| RoboDojo / IsaacLab / cuRobo | `f57e1633ffed59761bc8e568cfe7530c4b33381c` / `afca7b09d60d8beb9c1cb28b43066499940b969b` / `d17b54ce32cba095c0b000c4c58777075d11de0e` |
| SAM3 权重 | 上游推荐的 ModelScope 来源，revision `f8ee5d16d5c30d0e87b1d22cbd358ce97761df56`；safetensors SHA256 `6d06f0a5f84e435071fe6603e61d0b4cc7b40e0d39d487cfd4d67d8cc11cc14a` |
| Pi0.5 | 现有授权 RoboDojo checkpoint `59999`；`pi05_base_aloha_full_sim_arx-x5_seed_0` / `arx_x5_sim` / joint |
| Cosmos 访问检查 | Policy revision `cb689ec0e3347c13667d70a78a3447388f5c3bb8` 可访问；基座/tokenizer revision `f50c09f5d8ab133a90cac3f4886a6471e9ba3f18` 为 403 GatedRepo |

版权、许可证及方法来源保留在 `licenses/`；最终实现进入 OpenRSI 分层模块，没有方法 submodule。
EmbodiedEvo 上游初次核对仍无项目级许可证；本轮按用户后续指示不以此阻断开发。
未迁入旧分支排除的上游 worker/snippet；使用已有共享沙箱 kernel 和独立协议实现。
HF token 仅在本机访问检查进程内读取，身份检查 200，未写入代码、远端环境或日志。

独立环境在 `environments/{sim,datasets,perception,policy-openpi}`；借用安装的只读路径，
新依赖进入自己的环境。SAM3 的 Torch/TorchAudio 必须匹配，实际为 2.7.0+cu128；
Transformers 5.22.2。数据环境 LeRobot 0.6.1 / PyAV 15.1.0。一次一个 native sim。
OpenPI fork 为 `53c5da5a01bc720d1cf0e6ab6ed212e8cef0eda2`，已核对 tracked clean；
`worklogs/pi05-checkpoint-receipt.json` 保存实际 18 个 checkpoint 文件（12,440,992,402 字节）
的逐文件 SHA256，而非仅依赖目录名。
没有停止其他人的实验或修改共享环境。A800 用于原 checkout/CPU/Git，实际 GPU 仿真用 5090。
保留的诊断包括不稳定场景重载、USD Stage deepcopy、相机名不匹配、旧 UI marker 被删除、
固定经验被 recent selector 丢弃及 instruction 样本漏导出；修复后的新回合和原失败分开。

当前刚体 reset 不承诺布料/流体。图像空间替代不是 VGGT；非阻塞专家和 Cosmos 未实现。
经验文件可执行不等于学会物体操作；Generalization 效果批次和模型 B 尚不在本轮结果中。

## 测试、UI 与协作影响

145 个直接受影响的测试通过（45 个依赖弃用警告）；输出在
`worklogs/capabilities-final-regression.log`。从 5090 checkout 执行：

```bash
BASE=/home/ubuntu/fyhong/openrsi_v03_validation
PATH="$BASE/environments/datasets/bin:$PATH" OMP_NUM_THREADS=2 OPENBLAS_NUM_THREADS=2 \
  "$BASE/environments/datasets/bin/python" -m pytest -q \
  tests/test_architecture.py tests/test_benchmark_boundaries.py \
  tests/test_native_methods.py tests/test_native_methods_recording.py \
  tests/test_emerge_orchestration.py tests/test_emerge_perception.py \
  tests/test_embodied_evo_playground.py tests/test_embodied_evo_history.py \
  tests/test_training_recording.py tests/test_instruction_datasets.py \
  tests/test_dataset_collection.py tests/test_live_ui.py tests/test_ui_browser.py \
  tests/test_ui_experiments.py tests/test_ui_method_state.py tests/test_robodojo_adapter.py
```

覆盖 architecture、benchmark boundaries、
native methods/recording、EMERGE orchestration/perception、Evo Playground/history、
training/instruction/collection、live UI/browser/launch/method state 和 RoboDojo adapter。
没有以替身测试代替上文原生证据。

共享改动理由与兼容性：

- `agent.py` / `agent_paths.py` / `execution_features.py`：附着环境预览、独立方法配置验证及相对路径固定；旧 EMERGE 不启用 orchestration 时仍用旧流程。
- `agent_run.py` / `capability_execution.py`：装配、可选逐控制监控和 reset 回调；默认监控为空，未增共享 core 类型。
- RoboDojo host/state：启动前启用原生相机同步、仅 Playground 选择 reset codec；状态复制保留 live USD handles。
- 模型 registry/local adapter：增加按需 SAM3 adapter，无启动时权重导入。
- datasets 两文件：补识别规范化 structured decision 和真实配置 model 标签，原始回执不改写。
- CLI/UI：默认只读不变，显式 manifest 才启用有限启动；Runtime 管进程，UI 无 Runtime 依赖。Linux 取消覆盖进程组；Windows 当前仅直接子进程。

内置 UI 修改：可选实验下拉启动/取消、计划/验证/恢复状态、代码预算显示；修复 footer 更新
误删目录 marker 导致页面不刷新，并补每个 job 的持久 JSON。浏览器关页不会取消作业；
须点 Cancel 或停止 launcher server。截图位于 `worklogs/ui-paired-tests/`、`ui-boundaries/`；
关键 EMERGE 页面和方法状态截图在 `worklogs/ui-capabilities-final/`；这些是在 UI 刷新修复后
重新读取真实回合生成的截图。首轮有问题的页面截图仍在旧路径，未拿它冒充修复后证据。

已在 main v0.3 上复用 HexaShell 的 cell kernel/隔离和既有 CLI/工作流契约；没有另起通用工具循环。
核对远端缓存的 `user/zhanxch/v02_add_HexaShell`：与 main 的共同祖先为
`4d09046a6d80691a97f3d5f9035bf514156b7c56`，相对 main 独有 9 提交、main 独有 3 提交；
本轮没有合并该分支或重写其 CLI/工作流，而是针对当前 main 的实际接口扩展。
多人合并需重点查看公共配置、agent_run、RoboDojo host、datasets 和 UI 文件；方法特有逻辑
保持独立文件。main 核对仍为上述 c5a0c84，未改基线同步，也未覆盖他人工作。

使用命令见 [简明 usage](../emerge-embodied-evo-usage.zh-CN.md)，后续 PR 文案见
[草稿](emerge-embodied-evo-v03-pr-draft.md)。全部新增提交及 Author/Committer 元数据随
交付的 `delivery-receipt.json` 保存；该文件在仓库外，避免最终提交自引用 SHA。

完整记录备份交付路径为 5090 的
`/home/ubuntu/fyhong/openrsi_v03_validation/capability-validation-records.tar.gz`，
包含 runs/worklogs，SHA256 放同名 `.sha256`；不含权重环境、HF token 或 SSH 认证。
新增提交 bundle、阶段日志、官方读回审计 JSON、UI 截图和原生短视频另有精简证据包。
短视频为三相机真实帧，展示版 5 fps、训练数据仍为 25 Hz，均保留任务 false 标记。
