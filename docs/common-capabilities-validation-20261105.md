# C01–C30 共用能力验收记录

> 后续架构调整已修复通用模型缺文件预检、异常 Trial 账本，并向 LIBERO-PRO 原生构造传入显式控制频率。下表保留本次原始验收结果；频率修复仅通过配置与记录接口测试，仍需新的真实轨迹导出验收。详见 [架构调整记录](archive/architecture-adjustment-20261105.md)。原 `current_limit` 测试中的 C01/C25/C27 已改为正向验收断言。


日期：2026-11-05。按[功能矩阵](rsi-feature-validation-matrix.md#matrix-c)逐项检查，结论覆盖当前有未提交改动的工作区；不能仅靠HEAD重建此次代码。分支：`xzx/user/openrsi_v0.3`，HEAD：`01c93cd31a965dbeb3ff99366302a1435dbc32d8`。

**结果：部分通过 14 项；通过 14 项；未实现完整协议 1 项；失败（真实路径） 1 项。** “通过”限定于表中明确写出的入口和验证层级，不代表所有模型/benchmark组合或论文指标均已验收。

- 基础回归：1127项测试、6个子测试通过，无失败/跳过。
- 新增11项针对性测试通过。其中 `current_limit` 测试是成功复现已知缺口，不是该功能通过。
- 真模型：Codex `gpt-6-astra / xhigh` 两次调用；官方LIBERO Pi0.5本机权重一次推理。
- 真环境：LIBERO-PRO `libero_object_swap / task 2 / seed 0`，预测5步、提交并执行3步，未完成任务。
- 真训练导出：Codex产生2条ShareGPT样本；真实机器人LeRobot导出失败，未伪造频率。
- 真HTTP界面：读取本次模型/策略/环境记录成功；未进行浏览器截图验收。

本轮仅新增验收测试和报告，没有修改业务实现或第三方源码，也未推送GitHub。测试集合与人工色块、短仿真均服务于合同检查，不作为任务成功率或算法收益数据。

[可筛选CSV](common-capabilities-validation-20261105.csv) · [逐测试机器结果](../runs/common-capabilities-validation-20261105/c01-c30-results.json) · [新增验收测试](../tests/test_common_capabilities_audit.py)

验证层级：U=纯算法/格式；C=组件闭环（可有模型/环境夹具）；S=真实服务；E=真实仿真。本次Campaign跨场景机制由组件夹具验证，没有新增完整学习/测试轨迹。

## 逐项结论

| ID / 功能 | 结论 / 层级 | 已验证行为 | 缺口与适用范围 | 架构定位 |
| --- | --- | --- | --- | --- |
| **C01** 资源配置→显式模型/仿真资产定位 | 部分通过；U/C/S | legacy local_pi05 缺权重在启动前拒绝；缓存损坏不接受；真实 pi05_libero_rlinf 加载本机权重并推理。 | 通用 local_policy 对不存在的 weights 会先进入子进程启动；各模型缺少一致的宿主预检、版本指纹记录。 | config/assets 定义资源；integrations 预检；runtime 启动。 |
| **C02** 功能角色→服务绑定 | 通过；C/S | 同服务不同角色保留独立 session/profile；不同服务可并行；真实 Codex planner/verifier 共享实例但后者看不到前者 marker。 | 通过范围为这些绑定与隔离语义，不代表每个执行模式已接入统一服务配置。 | core.services + runtime.services，现有定位合理。 |
| **C03** 模型响应→决策/工具调用 | 通过；C/S | 无效提议/未知工具在执行前拒绝；Responses 不完整/拒答/非法结构不能冒充有效动作；真实 Codex JSON 通过 schema。 | 各 provider 的错误分支由替身覆盖；本轮真实结构化响应只验证 Codex。 | integrations 解析协议，components 校验决策，runtime 执行。 |
| **C04** 请求消息→真实图文传输 | 部分通过；C/S | Codex 真实识别红/蓝图顺序；Qwen/Responses 的图文装配合同测试通过。 | 没有真实 Qwen/Responses 服务调用；Shell 外部代理内部完整请求仍不可观察。 | context 构造输入；integrations 传输；不能用 schema 结果代替连通性。 |
| **C05** 工具调用→同调用对应反馈 | 通过；C | 重复 call_id 不重放动作；多次提交与工具结果保留关联，不伪造模型 tool call。 | 模型与环境为夹具；实际传输返回内容的服务差异另见 C04/C28。 | core.decisions + runtime.agent_loop/recording。 |
| **C06** usage→原始用量及缺失状态 | 通过；U/C/S | 缺失 usage 不补零；累计 session 不重复累加；截断/失败状态有区分；两次真实 Codex 调用具有实际 token，UI 可读。 | usage_observations=0 表示没有观测，不是 token=0；真实网络断流未人为制造。 | integrations 留原始用量，analysis 汇总，runtime 保存证据。 |
| **C07** 能力清单→受约束工具集合 | 通过；U/C | 工具 allowlist、只读角色及 Test 写入权限均被约束，越权请求不产生动作。 | 这是框架能力权限验证，不等于隔离任意恶意 Python；后者见 C29。 | components.tools 声明，runtime 约束，config 开放。 |
| **C08** 原生观测→公共观测 | 通过；U/C/E | 不同原生 codec 的时钟/隐私字段合同通过；真实 LIBERO-PRO 两个 256×256 RGB 视图与本体状态可读。 | 真实环境仅 LIBERO-PRO；其他 benchmark 为夹具。两相机是该 benchmark 的公开接口，不应硬改成三相机。 | integrations.benchmarks.codec；相机/机器人差异由合同显式描述。 |
| **C09** 动作请求→真实执行回执 | 通过；C/E | 终止截断与零步拒绝测试通过；真实 Pi0.5 预测5步、显式提交3步、实际执行3步，随后空 chunk 为0步。 | 真实运行没有中途终止；申请10步只执行3步的分支由夹具覆盖。真实短场景时限另见 D02。 | benchmark 回执为权威，runtime 预算与记录不得猜测。 |
| **C10** 多调用→单一机器人执行权 | 通过；C | 单执行会话、主线程约束、只读观察者及策略 update+predict 原子性通过。 | 并发使用固定服务夹具验证；没有对真实 GPU 环境发并发写入。 | runtime.services 串行化，benchmark session 守线程边界。 |
| **C11** 超时/取消→有限停止与清理 | 部分通过；C | 代码死循环/取消可清理所属 worker；服务关闭拒绝新调用；启动失败回收子进程。 | ServiceRuntime.close 等待 active==0；若适配器不返回且不遵守自身 timeout，没有统一强制取消/总关闭时限。 | runtime 定义取消合同；integrations 负责打断具体传输/子进程。 |
| **C12** 新 trial→新会话与状态 | 通过；C | 三个 Trial 使用新服务实例，冻结知识显式传入 Test；cell 同会话持久，新会话不继承旧 Python 状态。 | 通过当前 Agent/Campaign/Evo 路径；其他宿主加入 Campaign 仍需 C21 执行器适配。 | runtime 管会话生命周期，memory 管显式知识。 |
| **C13** 预算→独立物理步/调用数/时间限制 | 部分通过；C | 物理步、工具/决策、cell 预算各自限制；PyRUA deadline 防止继续派发。 | 通用 Agent 没有统一 wall-clock/deadline 配置；各执行器时间限制分散，不能宣称所有入口三类预算均已统一。 | core 预算合同，runtime 统一计数；methods 只分配预算。 |
| **C14** 模型结束声明→原生评分 | 通过；C/E | LLM finish 不覆盖环境评分；服务失败不伪造成功；真实3步环境仍为 running/success=false，未宣称完成任务。 | 基础设施故障的 Campaign 逐 Trial 账本仍有 C27 问题；不能据 success=false 独自判断已完成且失败。 | benchmark 评分，runtime 分离执行状态，analysis 决定分母。 |
| **C15** 部分执行错误→已执行前缀 | 通过；C | 中途异常只保留实际前缀，不重放后缀；控制器中断不混同自然终止。 | 错误触发使用夹具，真实运行未主动制造机器人异常。 | core 错误/回执，runtime 结算前缀。 |
| **C16** 交互→不可变原始记忆单元 | 通过；U/C | 写入和读出均隔离可变数据；anchor 不改原库；重复ID改写和区间重叠被拒绝。 | frozen dataclass 本身不是深不可变；存储边界的 deepcopy 才保证提交记录不被外部改写。 | memory.definition/management；当前归属合理。 |
| **C17** 历史→可替换模型视图 | 部分通过；U/C | full/anchor/recent 选择与编码可替换，图像窗口保留规则有测试。 | 不同 cells/原生会话仍有独立历史表示，没有同一份历史覆盖全部视图的公共闭合性验收。 | memory_out 选取；context 编码；保留各方法取样差异。 |
| **C18** reset/换任务→记忆边界 | 部分通过；U/C | 普通记忆清空、任务作用域隔离、非法reset不破坏历史，以及Test禁止reset通过。 | Playground 同场景 reset 尚不支持；保留变量/调用数、更新控制段的原协议无法验收。 | runtime 触发生命周期，memory 执行清理/保留。 |
| **C19** 知识产物→版本与证据来源 | 部分通过；U/C | 经验累积证据、冲突留档、发布幂等、附件与冻结哈希可追踪。 | 缺统一知识产物父版本/适用范围/生产轨迹合同；不是所有 skill 写入都要求来源。 | 共享产物引用放 core，具体产物协议留 memory，不强制统一正文。 |
| **C20** 工作知识→冻结只读版本 | 通过；C | 两种知识协议可冻结；内容篡改被拒；空库或只有索引不能算知识迁移；冻结不覆盖源目录。 | 这里验证显式工具/快照完整性，不声称所有执行器都有操作系统级只读挂载。 | memory 内容协议 + runtime.campaign_knowledge 生命周期。 |
| **C21** 外层阶段→内层执行器 | 部分通过；C | 内置 Agent/Exploration 与显式插件执行器可用；未知执行器在创建输出前拒绝。 | ICL、窗口监督、HexaShell、PyRUA 尚未全部具备 TrialExecutor 适配，不能任意组合。 | methods 决定阶段，core.TrialExecutor 合同，runtime 运行。 |
| **C22** 冻结→评测场景集合 | 未实现完整协议；C | 现有固定 stages 和冻结依赖检查可工作；实测 sampler 字段不支持，旧目录不能恢复。 | 冻结后生成并封存测试集、重启读取同一场景计划未实现；这不是测试环境缺依赖。 | methods 选场景；runtime 保存清单与恢复ledger。 |
| **C23** 真实调用→四类运行记录 | 通过；C/S/E | 真实模型、策略、benchmark与runtime记录可由统一读取器和HTTP界面分类读取；一次调用的输入输出可关联。 | 未观察到的外部内部交互不补造；真实运行两模型角色共2条对话。 | runtime.recording 写入，analysis/ui 只读。 |
| **C24** 模型交互→多模态训练样本 | 部分通过；C/S | 真实Codex两条交互已导出为2条LLaMA-Factory ShareGPT样本；夹具证明失败任务文本保留，零模型调用不编造对话。 | Shell 外部会话缺完整输入时不能作为完整训练样本；整次基础设施失败的运行按现有策略不发布训练集合，原日志保留。 | runtime.datasets 导出真实证据；analysis 读取，不另造transcript。 |
| **C25** 机器人控制→LeRobot v3 | 失败（真实路径）；C/E | 5帧/3相机/2次零步请求的夹具导出与官方读回通过；真实LIBERO-PRO的3条控制记录缺fps。 | 真实视频与LeRobot导出失败，ValueError要求显式控制频率；原始日志完整保留。不能用夹具结果覆盖实测失败。 | 频率应由benchmark适配读取真实控制配置；runtime不得猜fps。 |
| **C26** 算法代码→许可/资产边界 | 部分通过；U/C | 目录依赖、默认不夹带经验、显式先验、资源路径边界测试通过。 | 未在完全移除第三方方法源码的干净安装中重验所有入口；部分上游授权状态仍待明确，测试不能替代许可判断。 | licenses/assets/integrations；不用算法测试通过推断授权。 |
| **C27** 运行集合→可比评测统计 | 部分通过；U/C | 已知/未知字段区分；运行中环境不提前赋最终分数。 | 故障Trial异常使Campaign退出；父记录保留error，但trials中没有该条，active身份消失；完整失败分母与配对评测未实现。 | runtime 留完整结果账本，analysis 做配对和分母。 |
| **C28** 服务调用→可替换真实后端 | 部分通过；C/S | 真实Codex与本机Pi0.5接通，RPC合同和Qwen/Responses适配夹具通过。 | 本轮未真调Qwen、官方Responses、SAM3、OpenWAM/Cosmos/Robometer；不把已注册名称算连接成功。 | integrations 各后端独立验收，runtime 角色调用共用。 |
| **C29** 代码执行→受控工作区与权限 | 部分通过；C | 数值计算、import边界、路径/symlink约束、死循环清理通过。 | 不同cells约束强度不同；未验证全部路径都在容器/系统级拒绝联网、隐藏文件访问或任意逃逸，不能宣称安全沙箱统一完备。 | integrations.isolation与runtime；methods仅声明能力需要。 |
| **C30** 快照/索引→实时 UI 可发现记录 | 部分通过；C/S | 新增Trial能实时发现；真实HTTP读到2条对话、角色、2张输入图和token，机器人与策略分类可读。 | Campaign父级不是受支持的manifest，没有父级总览；真实LIBERO视频不可用是C25问题。本轮未做浏览器像素级截图验收。 | analysis索引/增量读取，ui展示；runtime不承担页面渲染。 |

## 实际缺陷和修复顺序

| 优先级 / 编号 | 关联功能 | 可重复证据 | 建议处理 |
| --- | --- | --- | --- |
| P0 / D01 | C25、C30 | 真实控制3步已保存，但视频报 `Robot video requires a recorded control frequency`，训练导出报 `LeRobot recording requires an explicit integer control frequency` | 在LIBERO适配层从真实环境配置取得控制频率；补真实记录导出与读回验收，不在导出器硬填常数 |
| P0 / D02 | C08、C09、C13 | `max_steps=3` 的LIBERO-PRO在reset的原生初始化动作中耗尽horizon，子进程退出，宿主收到EOFError | 区分原生初始化/场景horizon与用户执行预算；配置提前拒绝无法初始化的限制，并保留可读错误。短验收限制runner的动作预算 |
| P1 / D03 | C27 | 注入executor OSError后父campaign为error，`trials=[]`，最终记录无active | 每次开始Trial就创建账本项，结束时记录任务结果和执行有效性；异常也保留stage/attempt/目录 |
| P1 / D04 | C01 | local_policy 对缺失weights仍进入Popen；legacy local_pi05则在构造时拒绝 | 各模型提供轻量资产预检和版本身份，不启动GPU进程才能发现路径错误 |
| P1 / D05 | C11、C13 | service关闭等待在途调用；Agent无总deadline | 定义协作取消与关闭时限；可强制结束的工作放隔离进程，不能假设能安全杀Python线程 |
| P2 / D06 | C22 | sampler字段被拒；现有目录禁止resume | 实现冻结后场景计划、持久化清单、恢复ledger；不要用重新随机采样替代恢复 |
| P2 / D07 | C19、C21、C30 | 产物父版本、部分Trial适配与Campaign父级UI未齐 | 分别补共享产物引用、执行器适配、只读父级索引；不新增论文专属顶层框架 |

D01、D02发生在真实环境；D03、D04由无网络、无GPU的针对性反例复现；D05同时由现有关闭测试和接口源码确认。以上缺陷本次尚未修复。

## 真实运行证据

| 检查 | 记录 | 结果 |
| --- | --- | --- |
| 基础回归 | [pytest.log](../runs/common-capabilities-validation-20261105/pytest.log) · [JUnit](../runs/common-capabilities-validation-20261105/pytest.xml) | 1127测试+6子测试通过 |
| 新增边界验证 | [audit.log](../runs/common-capabilities-validation-20261105/audit.log) · [JUnit](../runs/common-capabilities-validation-20261105/audit.xml) | 11通过，包括明确命名的缺口复现测试 |
| Codex图文/角色隔离 | [结果](../runs/common-capabilities-validation-20261105/real-codex-result.json) · [运行目录](../runs/common-capabilities-validation-20261105/codex) · [脚本](../runs/common-capabilities-validation-20261105/real_codex.py) | colors=[red,blue]；verifier marker=null；2个独立session |
| 真Pi0.5与机器人控制 | [结果](../runs/common-capabilities-validation-20261105/real-robot-result.json) · [运行目录](../runs/common-capabilities-validation-20261105/libero-policy-attempt3) · [策略日志](../runs/common-capabilities-validation-20261105/pi05-service.log) · [脚本](../runs/common-capabilities-validation-20261105/real_robot.py) | 模型返回5步，执行3步；2个256×256 RGB视图；任务未完成 |
| 实际训练导出 | [导出结果](../runs/common-capabilities-validation-20261105/real-export-result.json) · [隔离数据集合](../runs/common-capabilities-validation-20261105/datasets) | 2条ShareGPT成功；机器人因缺fps失败 |
| 实际界面HTTP读取 | [结果](../runs/common-capabilities-validation-20261105/real-ui-result.json) · [脚本](../runs/common-capabilities-validation-20261105/check_real_ui.py) | 发现4个运行（含两次失败）；2条真实对话、图像、token可读 |
| 场景极短horizon失败 | [attempt2日志](../runs/common-capabilities-validation-20261105/real-robot-attempt2.log) | 原生初始化时terminated，非模型失败 |

首轮实测脚本缺少multiprocessing的main保护，启动子进程时重复创建输出目录；这是验收脚本错误，已修正，不计入OpenRSI缺陷。保留[首轮日志](../runs/common-capabilities-validation-20261105/real-robot.log)。第二轮暴露D02，第三轮采用正常原生horizon，仅主动执行3步。没有修改旧失败记录，也没有把第三轮说成完整任务成功。

真实机器人脚本初版设置了未触发自动训练导出的 `primary=dual`；实际验收另行显式调用 `finalize_with_runtime`，确认D01。脚本现已改为合法配置 `primary=both`。报告中的导出结果以显式调用产物为准。

## 可重复执行的测试节点

完整单测可运行 `.venv/bin/python -m pytest tests -q`；仅新增反例运行 `.venv/bin/python -m pytest tests/test_common_capabilities_audit.py -q`。下面列出的测试均在本次JUnit中找到且通过；参数化用例会展开为多个节点。真实服务结果另以上表为准。

### C01 资源配置→显式模型/仿真资产定位

- [tests/test_common_capabilities_audit.py](../tests/test_common_capabilities_audit.py)：`test_c01_current_limit_generic_policy_spawns_before_weights_validation`、`test_c01_legacy_policy_rejects_missing_weights_before_spawn`
- [tests/test_artifact_download.py](../tests/test_artifact_download.py)：`test_cached_corruption_is_not_accepted`
- [tests/test_architecture.py](../tests/test_architecture.py)：`test_invalid_model_root_raises_without_changing_process_directory`

### C02 功能角色→服务绑定

- [tests/test_services.py](../tests/test_services.py)：`test_judge_continuations_do_not_cross_roles_or_sessions`、`test_shared_instance_independent_profiles_sessions_and_lifecycle`
- [tests/test_execution_layers.py](../tests/test_execution_layers.py)：`test_independent_services_progress_while_shared_service_serializes`

### C03 模型响应→决策/工具调用

- [tests/test_agent_capabilities.py](../tests/test_agent_capabilities.py)：`test_model_agent_only_sees_allowed_tools_and_validates_before_execution`、`test_preflight_batch_prevents_partial_execution_for_invalid_proposals`
- [tests/test_structured_providers.py](../tests/test_structured_providers.py)：`test_responses_rejects_incomplete_refused_tool_and_invalid_results`

### C04 请求消息→真实图文传输

- [tests/test_agent_capabilities.py](../tests/test_agent_capabilities.py)：`test_model_images_are_attachments_and_environment_truth_is_omitted`、`test_structured_qwen_service_preserves_multiple_images_and_validates_result`
- [tests/test_structured_providers.py](../tests/test_structured_providers.py)：`test_native_qwen_screen_and_responses_judge_use_existing_role_contract`

### C05 工具调用→同调用对应反馈

- [tests/test_agent_capabilities.py](../tests/test_agent_capabilities.py)：`test_duplicate_call_id_never_reexecutes`
- [tests/test_training_recording.py](../tests/test_training_recording.py)：`test_tool_feedback_remains_linked_without_fabricating_a_model_tool_call`
- [tests/test_interaction_storage.py](../tests/test_interaction_storage.py)：`test_multiple_public_submissions_and_tool_feedback_are_lossless`

### C06 usage→原始用量及缺失状态

- [tests/test_common_capabilities_audit.py](../tests/test_common_capabilities_audit.py)：`test_c06_absent_and_partial_usage_are_not_fabricated`
- [tests/test_experiment_recording.py](../tests/test_experiment_recording.py)：`test_native_usage_is_latest_total_per_service_session`、`test_usage_counts_provider_calls_not_transport_copies`
- [tests/test_llm_conversations.py](../tests/test_llm_conversations.py)：`test_incomplete_calls_scoping_and_status_only_events`
- [tests/robot_cells/test_llm.py](../tests/robot_cells/test_llm.py)：`test_stream_failures_are_retried`

### C07 能力清单→受约束工具集合

- [tests/test_services.py](../tests/test_services.py)：`test_unknown_capabilities_rejected_before_start`
- [tests/test_agent_capabilities.py](../tests/test_agent_capabilities.py)：`test_model_agent_only_sees_allowed_tools_and_validates_before_execution`
- [tests/test_native_methods.py](../tests/test_native_methods.py)：`test_method_rejects_missing_verifier_and_test_write`
- [tests/test_hexashell_workflow.py](../tests/test_hexashell_workflow.py)：`test_read_only_tools_cannot_dispatch_actions_and_partial_failure_keeps_budget`

### C08 原生观测→公共观测

- [tests/test_common_capabilities_audit.py](../tests/test_common_capabilities_audit.py)：`test_c08_codec_camera_identity_and_rgb_do_not_depend_on_mapping_order`
- [tests/test_core_contracts.py](../tests/test_core_contracts.py)：`test_episode_uses_native_lifecycle_and_authoritative_step_clock`
- [tests/test_benchmark_boundaries.py](../tests/test_benchmark_boundaries.py)：`test_policy_request_adapter_preserves_camera_order_and_array_contract`
- [tests/test_pyrualean.py](../tests/test_pyrualean.py)：`test_observation_excludes_depth_calibration_truth_and_extra_metadata`

### C09 动作请求→真实执行回执

- [tests/test_agent_capabilities.py](../tests/test_agent_capabilities.py)：`test_ik_rejection_is_zero_step_memory_then_replanning`、`test_terminal_discards_unexecuted_suffix_and_records_partial_chunk`
- [tests/test_owned_backends.py](../tests/test_owned_backends.py)：`test_native_codecs_report_running_and_actual_action_count`

### C10 多调用→单一机器人执行权

- [tests/test_services.py](../tests/test_services.py)：`test_environment_single_writer_and_read_observer`、`test_thread_bound_environment_rejects_worker_thread`
- [tests/test_agent_capabilities.py](../tests/test_agent_capabilities.py)：`test_runner_requires_owner_thread`
- [tests/test_execution_layers.py](../tests/test_execution_layers.py)：`test_atomic_policy_prediction_cannot_observe_another_clients_input`

### C11 超时/取消→有限停止与清理

- [tests/test_execution_layers.py](../tests/test_execution_layers.py)：`test_service_shutdown_waits_for_accepted_work_and_rejects_new_work`
- [tests/test_pyrualean.py](../tests/test_pyrualean.py)：`test_noncooperative_cell_is_bounded_and_worker_reaped`
- [tests/test_native_methods.py](../tests/test_native_methods.py)：`test_cancellation_closes_worker`
- [tests/test_services.py](../tests/test_services.py)：`test_local_pi05_failed_start_reaps_owned_child`

### C12 新 trial→新会话与状态

- [tests/test_campaign.py](../tests/test_campaign.py)：`test_campaign_uses_actual_agent_runtime_and_dialogue_recorder`
- [tests/test_native_methods.py](../tests/test_native_methods.py)：`test_code_persistence_feedback_failure_close`、`test_freeze_only_knowledge_fresh_test_and_reset_denied`

### C13 预算→独立物理步/调用数/时间限制

- [tests/test_agent_capabilities.py](../tests/test_agent_capabilities.py)：`test_custom_workflow_cannot_exceed_runtime_tool_budget`
- [tests/test_pyrualean.py](../tests/test_pyrualean.py)：`test_deadline_prevents_dispatch`、`test_native_and_cell_budgets_preserve_last_step`
- [tests/test_native_methods.py](../tests/test_native_methods.py)：`test_step_budget_and_primitive_signature`

### C14 模型结束声明→原生评分

- [tests/test_layered_exploration.py](../tests/test_layered_exploration.py)：`test_outer_flow_uses_environment_verdict`
- [tests/test_campaign.py](../tests/test_campaign.py)：`test_campaign_uses_actual_agent_runtime_and_dialogue_recorder`
- [tests/test_hexashell_adapter.py](../tests/test_hexashell_adapter.py)：`test_done_stops_harness_without_manufacturing_native_success`
- [tests/test_pyrualean.py](../tests/test_pyrualean.py)：`test_provider_failure_is_unscored_with_no_native_report`

### C15 部分执行错误→已执行前缀

- [tests/test_agent_capabilities.py](../tests/test_agent_capabilities.py)：`test_error_after_partial_motion_records_real_steps_without_replay`
- [tests/test_hexashell_workflow.py](../tests/test_hexashell_workflow.py)：`test_read_only_tools_cannot_dispatch_actions_and_partial_failure_keeps_budget`
- [tests/test_native_methods.py](../tests/test_native_methods.py)：`test_controller_interruption_is_not_mistaken_for_terminal`

### C16 交互→不可变原始记忆单元

- [tests/test_memory_protocols.py](../tests/test_memory_protocols.py)：`test_store_copies_units_and_observation_resources`
- [tests/test_agent_capabilities.py](../tests/test_agent_capabilities.py)：`test_anchor_changes_export_not_original_records`
- [tests/test_trajectory_memory.py](../tests/test_trajectory_memory.py)：`test_memory_store_rejects_overlaps_and_changed_retries`

### C17 历史→可替换模型视图

- [tests/test_memory_protocols.py](../tests/test_memory_protocols.py)：`test_same_archive_supports_two_output_protocols_without_reselection`
- [tests/test_layered_exploration.py](../tests/test_layered_exploration.py)：`test_recent_retains_whole_interactions_and_full_store`
- [tests/test_trajectory_memory.py](../tests/test_trajectory_memory.py)：`test_turn12_and_latest_replacement`
- [tests/test_memory_architecture.py](../tests/test_memory_architecture.py)：`test_compression_keeps_original_and_recent_images`

### C18 reset/换任务→记忆边界

- [tests/test_trajectory_memory.py](../tests/test_trajectory_memory.py)：`test_invalid_ingestion_or_reset_preserves_existing_history`、`test_merged_gap_archive_and_reset`
- [tests/test_memory_boundaries.py](../tests/test_memory_boundaries.py)：`test_scopes_do_not_leak_between_tasks_or_episodes`
- [tests/test_native_methods.py](../tests/test_native_methods.py)：`test_freeze_only_knowledge_fresh_test_and_reset_denied`

### C19 知识产物→版本与证据来源

- [tests/test_memory_architecture.py](../tests/test_memory_architecture.py)：`test_publication_corroboration_and_conflict_preserve_bank`
- [tests/test_layered_exploration.py](../tests/test_layered_exploration.py)：`test_publish_conflict_and_idempotence`、`test_successful_recipe_keeps_its_external_image_resources`
- [tests/test_campaign.py](../tests/test_campaign.py)：`test_test_mutation_is_detected`

### C20 工作知识→冻结只读版本

- [tests/test_campaign.py](../tests/test_campaign.py)：`test_empty_knowledge_is_not_transfer_success`、`test_experience_protocol_preserves_published_files_only`、`test_index_alone_is_not_transferable_experience`、`test_test_mutation_is_detected`
- [tests/test_native_methods.py](../tests/test_native_methods.py)：`test_freeze_cannot_overwrite_or_alias_source`

### C21 外层阶段→内层执行器

- [tests/test_campaign.py](../tests/test_campaign.py)：`test_cross_scene_knowledge_and_fresh_test`、`test_exploration_cells_are_unique_across_stages`、`test_registered_trial_executor_loads_only_selected_plugin`
- [tests/test_common_capabilities_audit.py](../tests/test_common_capabilities_audit.py)：`test_c21_unknown_executor_fails_before_creating_output`

### C22 冻结→评测场景集合

- [tests/test_common_capabilities_audit.py](../tests/test_common_capabilities_audit.py)：`test_c22_current_limit_existing_campaign_cannot_resume`、`test_c22_current_limit_post_freeze_sampler_is_not_a_supported_stage`
- [tests/test_campaign.py](../tests/test_campaign.py)：`test_invalid_campaign_rejected`

### C23 真实调用→四类运行记录

- [tests/test_experiment_recording.py](../tests/test_experiment_recording.py)：`test_exact_order_images_and_shared_history_are_portable`、`test_roles_sessions_parent_links_and_failures`
- [tests/test_interaction_storage.py](../tests/test_interaction_storage.py)：`test_multiple_public_submissions_and_tool_feedback_are_lossless`
- [tests/test_llm_conversations.py](../tests/test_llm_conversations.py)：`test_incomplete_calls_scoping_and_status_only_events`

### C24 模型交互→多模态训练样本

- [tests/test_training_recording.py](../tests/test_training_recording.py)：`test_harness_holds_stay_in_raw_logs_but_not_training_controls`、`test_primary_dialogue_contains_verbatim_target_and_readable_images`
- [tests/test_llamafactory_export.py](../tests/test_llamafactory_export.py)：`test_sharegpt_merges_user_blocks_and_keeps_tool_turns`
- [tests/test_llm_conversations.py](../tests/test_llm_conversations.py)：`test_shell_session_is_visible_without_fabricating_training_turns`
- [tests/test_dataset_collection.py](../tests/test_dataset_collection.py)：`test_completed_run_can_keep_failed_task_but_excludes_bad_episodes`

### C25 机器人控制→LeRobot v3

- [tests/test_common_capabilities_audit.py](../tests/test_common_capabilities_audit.py)：`test_c25_current_limit_libero_wrapper_has_no_frequency_contract`、`test_c25_five_frames_three_cameras_and_zero_step_calls`
- [tests/test_training_recording.py](../tests/test_training_recording.py)：`test_lerobot_preserves_control_alignment_and_uses_no_numpy_sidecars`、`test_unknown_fps_never_destroys_the_journal`

### C26 算法代码→许可/资产边界

- [tests/test_architecture.py](../tests/test_architecture.py)：`test_dependency_direction_and_cli_ownership`、`test_library_modules_do_not_own_executable_entrypoints`
- [tests/test_empty_defaults.py](../tests/test_empty_defaults.py)：`test_distributed_data_contains_no_memory_bank_or_score_records`、`test_historical_text_requires_explicit_opt_in`
- [tests/test_artifact_download.py](../tests/test_artifact_download.py)：`test_manifest_escape_rejected_before_network`

### C27 运行集合→可比评测统计

- [tests/test_analysis.py](../tests/test_analysis.py)：`test_summary_uses_recorded_metadata_and_does_not_assign_unknown_provider`
- [tests/test_common_capabilities_audit.py](../tests/test_common_capabilities_audit.py)：`test_c27_current_limit_failed_trial_has_parent_error_but_no_trial_result`
- [tests/test_experiment_recording.py](../tests/test_experiment_recording.py)：`test_nonterminal_benchmark_is_unscored_and_run_ids_do_not_collide`

### C28 服务调用→可替换真实后端

- [tests/test_services.py](../tests/test_services.py)：`test_real_http_rpc_roundtrip_and_no_remote_shutdown`
- [tests/test_owned_backends.py](../tests/test_owned_backends.py)：`test_same_lifecycle_over_real_rpc_and_service_binding`
- [tests/test_structured_providers.py](../tests/test_structured_providers.py)：`test_native_qwen_screen_and_responses_judge_use_existing_role_contract`

### C29 代码执行→受控工作区与权限

- [tests/robot_cells/test_sandbox.py](../tests/robot_cells/test_sandbox.py)：`test_sandbox_holds`
- [tests/test_native_methods.py](../tests/test_native_methods.py)：`test_native_numerical_snippets_and_import_boundary`
- [tests/test_layered_exploration.py](../tests/test_layered_exploration.py)：`test_memory_permissions_and_symlinks`
- [tests/test_pyrualean.py](../tests/test_pyrualean.py)：`test_noncooperative_cell_is_bounded_and_worker_reaped`

### C30 快照/索引→实时 UI 可发现记录

- [tests/test_common_capabilities_audit.py](../tests/test_common_capabilities_audit.py)：`test_c30_new_trials_are_discoverable_but_parent_is_not_a_run`
- [tests/test_live_ui.py](../tests/test_live_ui.py)：`test_http_live_calls_artifacts_and_static_assets`、`test_image_preview_references_verified_rasters_and_sdk_base64`
- [tests/test_campaign.py](../tests/test_campaign.py)：`test_campaign_uses_actual_agent_runtime_and_dialogue_recorder`

## 尚未执行的外部组合

Qwen、官方OpenAI Responses、SAM3、OpenWAM/Cosmos/Robometer本轮没有真实推理；没有新增RoboDojo/RoboCasa/RoboTwin真实轨迹。它们的对应代码或替身测试通过，不等于这些模型、所有机器人和仿真组合已接通。

没有因全量单测通过而删除这些待验项；没有把普通Campaign配置直接当作冻结后采样/迁移收益复现。
