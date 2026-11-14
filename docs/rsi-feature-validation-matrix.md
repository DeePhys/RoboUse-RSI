# 八个参考方案的原子功能与最小验收矩阵

**范围更新（2026-11-05）：** 本表来自源码审查，不再作为论文功能的唯一清单。新增[论文功能验收基线](rsi-paper-acceptance.md)，补足通用教训生产、跨模型/跨任务迁移等能力，并区分论文版本、代码公开程度和真实验证。已有测试结果保持原样。

这份清单用于回答三个问题：**用户复现一个方法到底需要哪些行为；每个行为最少怎样验证；它应该归哪个框架层。** 功能按独立输入、输出/状态变化、预算和失败分支拆分，不按论文名或Python文件数拆分。

范围是当前 OpenRSI 工作区与所固定的八个参考方案。既包含已有实现，也列出原方法必需但未接入、缺少完整公开生成流程，以及明确属于本项目扩展的能力。它是可追踪的功能基线，不声称穷尽每个上游可选插件或证明论文效果。

**此矩阵最初是源码审查和验收设计，清单本身不表示测试已通过。** C01–C30 后续逐项实测见[2026-11-05 共用能力验收报告](common-capabilities-validation-20261105.md)，其中包含真实失败与未实现项。 “已接”表示存在对应实现；相关测试文件是后续入口，不能据文件存在宣称本行全部通过。先前的总回归数量也不能代替逐行证据。

用户侧的主验收入口改为[按工作流组织的方案case](rsi-workflow-acceptance.md)：展示真实输入、工具执行、反馈去向与方法特有分支。本表用于将业务断点追溯到实现和模块，不替代case演示。

可筛选版：[完整CSV](rsi-feature-validation-matrix.csv)。Markdown与CSV的功能ID、刺激、断言一致；CSV可导入Excel或飞书多维表格。

## 先区分八种方法的研究对象

| 方案 | 方法的核心变化 | 主要适应/改进载体 | 本身是否要求跨任务自进化 |
| --- | --- | --- | --- |
| RoboICL | 示范与执行历史作为上下文，关键交互取样，预测动作闭环执行 | 当前轨迹上下文 | 不要求更新参数或跨任务优化 |
| Spotter | 筛查、专家升级、修复、交回和复核 | 监督状态与交互历史 | 不要求生成新skill |
| RPent | 分层经验引导原语/VLA工具，探索提炼与配方复用 | 文档经验与可执行配方 | 包含经验积累；各benchmark公开流程不同 |
| RoboProbe | 关节/末端动作表达、原生规划与执行反馈 | 当前规划上下文 | 不应强加自进化要求 |
| HexaShell | 新版：通用机器人API+cells+可选skill；旧版：任务工具优化 | 当前代码、通用工具、经审核skill/旧版工具程序 | 新版skill流程与旧版optimizer必须分开 |
| PyRUA-Lean | 代码内小循环减少模型交互；另有离线程序与Coder模型 | 当前代码、冻结程序或模型参数 | 在线baseline不等于离线RSI或GRPO训练 |
| EMERGE | 主线/分支计划、专家、视觉验证/中断、几何与VLA/WAM协同 | 计划状态、记忆、策略候选 | 候选搜索不等于跨任务学习 |
| EmbodiedEvo | 固定Playground中改代码/积累知识，冻结后独立Test | Skills/Lessons | 论文含跨场景、跨模型及跨任务迁移；自动跨任务探索是另一个扩展 |

三处纠正必须进入后续验收口径：

1. **EMERGE不是只有栈。** 通用`push/resolve`尚不覆盖主线指针、完成条件、更新类型、单调重试计数和计划版本绑定；其已核对WAM核心是局部best-of-N，不应凭“想象探索”四个字补出未定义的多步树搜索。
2. **EmbodiedEvo原版不是多任务Playground采样器。** 它在固定Playground学习并允许同场景reset，冻结后才采样Test场景。当前多场景Campaign是通用扩展；不能直接当成该协议复现。
3. **已发布的skill/程序不等于发布了生成器。** HexaShell旧版明确缺进化循环；PyRUA-RSI发布固定程序和评测端点，当前查阅版本未定位完整生成/选择管线。新版HexaShell的人工审核也不能被自动跳过后声称等价。

## 读表规则

| 记号 | 含义 |
| --- | --- |
| 已接 / 部分 / 未接 | 分别表示当前存在实现、只覆盖部分语义、尚未串入OpenRSI；均不自动表示真服务/真环境验收通过 |
| 缺源 | 在所查固定版本缺少完整参考实现；明确说明是已声明不发布，还是本次未定位 |
| 扩展 | OpenRSI可研究的能力，不能计作原版“遗漏” |
| P / D / U / X / L | P=公开实现可参考；D=有方法描述但无完整对应生成流程；U=公开参考不足/待定位；X=框架扩展；L=可见源码存在许可限制。P/L不是“没源码” |
| U / C / S / E / X / A（验证列） | U=纯算法契约；C=组件/执行器闭环；S=真实模型服务；E=短仿真控制；X=多回合/跨场景；A=配对效果评测。这里的X和公开性列的X分别解释，不混用 |

验证从左到右升级，例如`U→E`先验证数值/拒绝规则，再在真实环境验证控制语义。不是所有行都需要完整轨迹。`S`必须真的调用指定模型；替身、dry-run、import成功不算。每行的刺激与反例是验收设计，具体误差容限应由机器人/控制频率确定并写入配置，不能跨benchmark硬编码。

架构缩写：`components`负责算法和局部状态变换；`methods`负责顺序、分支和改进策略；`runtime`负责资源、执行、预算、取消和记录；`integrations`负责外部协议；`core`定义跨层数据；`config`声明方案；`analysis/ui`消费记录。

## 清单导航


| 范围 | 原子功能数 | 跳转 |
| --- | ---: | --- |
| 共用基础能力 | 30 | [C清单](#matrix-c) |
| RoboICL：通用 ICL 参考 | 18 | [I清单](#matrix-i) |
| Spotter：监督与干预 | 18 | [S清单](#matrix-s) |
| RPent：记忆引导的原语与VLA调度 | 23 | [R清单](#matrix-r) |
| RoboProbe：关节/末端规划 | 16 | [B清单](#matrix-b) |
| HexaShell：通用工具与代码控制 | 31 | [H清单](#matrix-h) |
| PyRUA-Lean：Python机器人代理 | 21 | [P清单](#matrix-p) |
| EMERGE：计划、专家与模型策略协同 | 25 | [E清单](#matrix-e) |
| EmbodiedEvo：Playground知识与独立Test | 23 | [V清单](#matrix-v) |

共 **205 个原子功能项**，其中共用基础能力30项。此数字是拆分数量，不是完成数量。

<a id="matrix-c"></a>
## 共用基础能力

这些能力只实现一次；方法通过配置或协议组合。共用不表示八个入口已经全部接通。

参考：框架契约。

当前代码定位：[decisions.py](../openrsi/core/decisions.py)、[types.py](../openrsi/core/types.py)、[core.py](../openrsi/runtime/services/core.py)、[recording.py](../openrsi/runtime/recording/__init__.py)、[campaign.py](../openrsi/orchestration/campaign/runner.py)、[campaign_knowledge.py](../openrsi/memory/knowledge/publication.py)。

相关已有测试（不代表下列每行都已覆盖）：[test_services.py](../tests/test_services.py)、[test_architecture.py](../tests/test_architecture.py)、[test_experiment_recording.py](../tests/test_experiment_recording.py)、[test_training_recording.py](../tests/test_training_recording.py)、[test_campaign.py](../tests/test_campaign.py)。

| ID / 独立功能 | 复用关系 | 当前状态 / 参考 | 归属或调整 | 最小验证刺激 | 通过标准与反例 | 级别 |
| --- | --- | --- | --- | --- | --- | --- |
| **C01** 资源配置→显式模型/仿真资产定位 | 全部 | 部分；legacy路径预检有，通用local_policy缺宿主权重预检；X | config+assets；下载与推理解耦 | 不存在的权重路径、正确路径各一次 | 前者预检失败且无模型调用；后者记录版本，不随包附带资产 | U→S |
| **C02** 功能角色→服务绑定 | 全部 | 已接；X | core.services+runtime.services | planner/verifier 绑定同服务，再分绑两服务 | 每次调用角色可追踪；共享服务不串会话 | C→S |
| **C03** 模型响应→决策/工具调用 | 全部 | 已接；多 provider 协议不同；X | integrations.providers→core.decisions | 有效调用、错误 JSON、未知工具各一条 | 有效调用只执行一次；错误不产生机器人动作 | C→S |
| **C04** 请求消息→真实图文传输 | 全部 | 已接；Shell 内部请求例外；X | integrations.providers；context 只构造输入 | 同一文本加红蓝两图，调用每个待验通道 | 真实请求含两图且顺序一致；不能只验 schema 就算服务接通 | S |
| **C05** 工具调用→同调用对应反馈 | 全部 | 已接；X | core.decisions+runtime.agent_loop | 连续两次同名工具，第一次报错第二次成功 | 反馈各归对应调用；不得因同名串结果或重复执行 | C |
| **C06** usage→原始用量及缺失状态 | 全部 | 已接；X | integrations 提供证据；runtime 记账 | 含 usage、缺 usage、流式截断各一次 | 缺失为未知，不能变零；重试次数与实际请求一致 | C→S |
| **C07** 能力清单→受约束工具集合 | 全部 | 已接；X | components.tools；runtime 执行授权 | Test 请求知识写入；只读工具请求运动 | 未开放能力拒绝；允许工具 schema 与真实参数一致 | U→C |
| **C08** 原生观测→公共观测 | 全部 | 已接；按 benchmark 验收；X | integrations.benchmarks codec | 三视图与一组关节状态，打乱源字段顺序 | 相机名、色序、单位、时间步稳定；无静默真值泄漏 | U→E |
| **C09** 动作请求→真实执行回执 | 全部 | 已接；X | core.types+runtime；计数由 benchmark 返回 | 申请10步、实际执行3步；另一次执行前拒绝 | 分别记3与0，保留停止原因；不得补7个假帧 | C→E |
| **C10** 多调用→单一机器人执行权 | 全部 | 已接；X | runtime；方法不能直接启动仿真控制线程 | 同时提交监控读请求与动作写请求 | 动作只在宿主所属线程串行；监控不直接改环境 | C→E |
| **C11** 超时/取消→有限停止与清理 | 全部 | 部分；worker超时/取消有，通用服务等待阻塞调用且无总关闭时限；X | runtime+integrations.isolation | 模型阻塞、cell 死循环、取消各一次 | 不再派新动作；所属子进程退出；错误原因保留 | C |
| **C12** 新 trial→新会话与状态 | 全部 | 已接于 Agent/Campaign；其他宿主部分；X | runtime；不是 memory 检索策略 | A 定义变量 marker，B 查询 marker | B 无 A 变量/隐式对话；只有显式知识可转移 | C→X |
| **C13** 预算→独立物理步/调用数/时间限制 | 全部 | 部分；步数/调用预算有，通用Agent缺总deadline；X | core 合同+runtime 记账；methods 决定预算分配 | 1次模型回复内含3个cell工具、10个动作 | 三类计数独立，任一预算到界均不超发动作 | C→E |
| **C14** 模型结束声明→原生评分 | 全部 | 已接；X | integrations.benchmarks+runtime | LLM 声称成功，环境 success=false | 结果仍失败；基础设施异常不得自动记成正常任务失败 | C→E |
| **C15** 部分执行错误→已执行前缀 | 全部 | 已接；统一错误类型仍可收敛；X | core.robot_errors+runtime | 动作执行2步后失败，后面排队3步 | 只记录2步并停止后缀；错误反馈保留已发生动作 | C→E |
| **C16** 交互→不可变原始记忆单元 | ICL/RPent/RoboProbe/Agent | 已接；cells 有独立历史表示；X | components.memory.definition/management | 写3个交互，对第1条构建不同视图 | 底层单元数量与内容哈希不变；查询不改原记录 | U |
| **C17** 历史→可替换模型视图 | 全部 | 部分；选择语义不同，不能强制同一算法；X | components.memory.memory_out+context | 相同历史分别 full/anchor/recent/image-window | 仅选取和表示改变；工具调用与反馈保持闭合 | U→C |
| **C18** reset/换任务→记忆边界 | 全部 | 部分；普通记忆边界有，Evo同场景reset未实现；X | runtime 触发；components.memory 执行 | 同任务新回合、不同任务、Playground reset 三组 | 分别按协议清理或保留；禁止默认继承历史 runs | C→X |
| **C19** 知识产物→版本与证据来源 | RPent/HexaShell/PyRUA/EMERGE/Evo | 部分；文档/快照有哈希，统一产物关系不足；X | components.memory；core 可补 ArtifactRef | 从A生成v1，再由B修订v2 | 保留生产轨迹、父版本、适用范围；拒绝无来源替换 | U→X |
| **C20** 工作知识→冻结只读版本 | RPent/Evo；其他可复用 | 已接两种协议；X | components.memory 协议+runtime.campaign_knowledge | 冻结后修改一个字节；Test 尝试写入 | 哈希不符拒绝；无知识/只有空索引不能冒充迁移 | C→X |
| **C21** 外层阶段→内层执行器 | 全部 | 部分；内置 agent/exploration；X | methods.campaign+core.TrialExecutor+runtime | 配置两个不同内层方法，插件另注册一类执行器 | 按各自 context 执行；未知类型预检失败；不隐式调用第三方方法库 | C→X |
| **C22** 冻结→评测场景集合 | 跨场景方法 | 部分；固定列表有，冻结后采样/封存未接；X | methods 选场景；runtime 持久化与校验 | 冻结v1后生成两测试场景，重启读取集合 | 集合不变、训练不可见测试名单；重复场景标记而非偷换 | X |
| **C23** 真实调用→四类运行记录 | 全部 | 已接；X | runtime.recording；analysis/ui 只读 | 一条 LLM 调用、策略调用、原生控制各一次 | 每条记录可关联输入输出；无调用的等待不伪装对话 | C→E |
| **C24** 模型交互→多模态训练样本 | 全部 | 部分；可观察交互导出有，原生Shell完整输入不可见；X | runtime 导出+analysis 读写 | 真实失败回答、无模型调用的动作拒绝各一例 | 前者保留实际交互；后者仅诊断；附件可解析，输出不凭空补全 | C |
| **C25** 机器人控制→LeRobot v3 | 全部 | 部分；夹具导出通过，真实LIBERO-PRO缺fps导致视频及LeRobot导出失败；X | benchmark codec+runtime 数据导出 | 5个真实控制步，3相机；加2次零动作调用 | 状态/动作/视频按真实步对齐；零动作不增帧 | C→E |
| **C26** 算法代码→许可/资产边界 | 全部 | 已接来源记录；部分上游授权待明确；X | licenses+assets+integrations | 干净安装，禁用全部第三方方法源码导入 | 仍可加载自有算法；模型/资产显式下载；不捆绑学习好的 skill | U→C |
| **C27** 运行集合→可比评测统计 | 全部 | 部分；故障Trial未入Campaign结果账本，统一配对协议不足；X | analysis；methods 不决定最终统计口径 | 同一任务seed、不同方法；另加一次服务故障 | 分开任务失败/故障/未开始；报告分母，不挑成功重试 | U→X/A |
| **C28** 服务调用→可替换真实后端 | 全部 | 部分；每个模型需单独接通验证；X | integrations.models/providers | 同一小输入分别给 GPT/Qwen/VLA/感知等指定服务 | 记录实际模型版本与返回；替身通过不能勾选真服务通过 | S |
| **C29** 代码执行→受控工作区与权限 | HexaShell/PyRUA/Evo | 部分；三种约束强度并不相同；X | integrations.isolation+runtime.cell_kernel | 允许 NumPy 计算；尝试读隐藏场景/联网/逃逸路径 | 按声明隔离级别拒绝；Python import 限制不冒充容器隔离 | C |
| **C30** 快照/索引→实时 UI 可发现记录 | 全部 | 已接 Trial 展示；Campaign 总览未接；X | analysis+ui；不放 runtime 渲染逻辑 | Campaign 中2个场景，运行中追加新对话和图像 | UI 能发现并更新每个 Trial；父级状态不伪装单轨迹 | C |

<a id="matrix-i"></a>
## RoboICL：通用 ICL 参考

核心是冻结模型根据示范与当前交互历史进行闭环控制；锚点是模型输入的取样规则，不是新的存储数据库。

参考：RoboICL 17b379a；MIT。

当前代码定位：[trajectory.py](../openrsi/memory/selection/trajectory.py)、[icl](../openrsi/execution/policies/icl)、[icl](../openrsi/config/icl)、[robodojo_execution.py](../openrsi/integrations/benchmarks/control/robodojo_execution.py)。

相关已有测试（不代表下列每行都已覆盖）：[test_icl_memory_strategies.py](../tests/test_icl_memory_strategies.py)、[test_trajectory_memory.py](../tests/test_trajectory_memory.py)、[test_owned_icl.py](../tests/test_owned_icl.py)、[test_icl_ik_execution.py](../tests/test_icl_ik_execution.py)、[test_icl_reference_setting.py](../tests/test_icl_reference_setting.py)。

| ID / 独立功能 | 复用关系 | 当前状态 / 参考 | 归属或调整 | 最小验证刺激 | 通过标准与反例 | 级别 |
| --- | --- | --- | --- | --- | --- | --- |
| **I01** 任务文档+机器人协议→初始提示 | C03/C08 | 已接；P | context+config；控制规格来自 benchmark | 给 align_blocks 与 general_pickup 两个任务 | 任务文字正确切换，单位和动作限制一致；不混入旧轨迹经验 | U→C |
| **I02** 三相机+本体状态→单次观测消息 | C04/C08 | 已接；P | benchmark 观测适配+context | 不同颜色3图和已知左右臂状态 | 相机顺序、图文对应正确；不是三个独立任务请求 | U→S |
| **I03** 显式示范→少样本片段 | C16/C19 | 已接；完整示范条件需对照；P | memory_in 协议；选择归 config | 载入1条两步示范与0-shot空示范 | 0-shot不读示范；1-shot动作和结果配对，来源可追踪 | U→C |
| **I04** 示范与在线历史→统一交互语法 | C03/C17 | 已接；P | memory 协议+context 编码 | 示范、历史各1组 observation/action/receipt | 角色、tool call和结果闭合；不可把示范当本轮执行 | U |
| **I05** 完整历史→full上下文 | C16/C17 | 已接；P | memory_out.FullTrajectoryView 相关实现 | 3次真实交互+一次零步拒绝 | 真实已调用的反馈可见；无删帧GAP；原始库不丢数据 | U |
| **I06** 预算与anchor数量→锚点计划 | C17 | 已接；P | memory_out；参数名不可混淆数量与间隔 | maximum=100,count=4,retain_latest=true | 锚点为0/25/50；不能把count=25解读为每25步 | U |
| **I07** 物理步区间→保留完整交互 | C09/C17 | 已接；P | memory_out.AnchoredTrajectoryView | 十步块覆盖0–60，锚点0/25/50 | 保留0–10、20–30、40–50和最新50–60；不截断工具对 | U |
| **I08** 省略连续交互→GAP表示 | C17 | 已接；P | memory_out.GapView+context | 沿用上一例，去掉10–20与30–40 | 标记对应省略区间；原始交互仍可查；正常步长不是GAP | U |
| **I09** 最新交互→临时尾部替换 | C17 | 已接；P | memory_out；不修改归档 | 追加60–70，原50–60非锚点 | 最新换为60–70，旧临时块进入省略区间；已固定锚点不删除 | U |
| **I10** 上下文图像上限→独立图像预算 | C05/C17 | 已接；不等价于anchor采样；P | context/图像选择组件 | 用相同锚点分别设图像上限2与8 | 删除规则可解释，工具文本仍闭合；无附件错配 | U |
| **I11** 模型输出→双臂末端增量序列 | C03/C07 | 已接；P | components.actions；方法只选调用 | 合法xyz/rotation/gripper序列，再给NaN/超限值 | 合法正确编译；非法在动作前拒绝并回传可修正原因 | U→E |
| **I12** 预测长度→执行前缀 | C09/C13 | 已接；P | runtime 控制预算 | 预测10步，执行预算3步 | 只执行3步，回执说明余下7步丢弃；下次基于新观测预测 | C→E |
| **I13** 连续末端目标→局部IK | C08/C09 | 已接；依赖机器人标定；P | components.actions+benchmark 控制适配 | 可达小平移、不可达位姿各一组 | 可达误差阈值按机器人设定；不可达零执行或报告实际前缀 | U→E |
| **I14** IK跳变→动作拒绝/修正 | C09/C15 | 已接；P | 动作校验组件；重试策略归 methods | 构造末端连续但关节跳变的解 | 保护触发，无隐含执行；记录是否真的向LLM发起修正请求 | U→C |
| **I15** 工具错误→有界模型修正 | C03/C11 | 已接；P | methods 决策规则+runtime预算 | 前两次非法序列，第三次合法；另一次持续非法 | 合法后只执行一次；超修正预算停止，不无限重试 | C→S |
| **I16** 部分终止→最后观测和回执 | C09/C14 | 已接；P | runtime+memory_in | 10步块第4步环境终止 | 最后记4步和终止图；不追加第5步、不捏造完整块 | C→E |
| **I17** 当前任务适应→任务间清空 | C12/C18 | 已接；P | runtime reset触发memory | A完成后启动B，示范单独显式配置 | B不继承A交互；若研究跨任务记忆需另定义外层 | C |
| **I18** 官方条件→对齐复现配置 | C26/C27 | 部分；有短轨迹，非官方统计复现；P | config 固定模型/示范/预算/控制器 | 同seed比较full与anchor，其他配置哈希一致 | 只能归因于记忆选择；Codex替代官方API需标注协议差异 | X/A |

<a id="matrix-s"></a>
## Spotter：监督与干预

核心是低成本筛查、升级专家、有限修复和交回控制。监督可以复用到 LLM 或策略执行，但不是任意执行器已自动兼容。

参考：Spotter e90090c；MIT。

当前代码定位：[window_supervision.py](../openrsi/orchestration/workflows/window_supervision.py)、[supervised_rollout.py](../openrsi/orchestration/supervision/runner.py)、[reviews.py](../openrsi/memory/selection/reviews.py)、[supervision.py](../openrsi/config/supervision.py)。

相关已有测试（不代表下列每行都已覆盖）：[test_window_supervision.py](../tests/test_window_supervision.py)、[test_spotter_presets.py](../tests/test_spotter_presets.py)、[test_supervision_examples.py](../tests/test_supervision_examples.py)、[test_structured_providers.py](../tests/test_structured_providers.py)。

| ID / 独立功能 | 复用关系 | 当前状态 / 参考 | 归属或调整 | 最小验证刺激 | 通过标准与反例 | 级别 |
| --- | --- | --- | --- | --- | --- | --- |
| **S01** 底层执行→固定监督窗口 | C09/C13 | 已接；P | methods 窗口频率；runtime 执行 | horizon=10、window_chunks=1，跑3窗口 | 边界0/10/20/30；参数不混为动作时长 | C→E |
| **S02** 窗口观测→筛查输入 | C04/C16 | 已接；P | context+memory_out | 两端图像、状态与任务，标注步数 | 引用真实窗口；缺图不得拿其他窗口补 | U→S |
| **S03** 轻量模型→风险分数和理由 | C02/C28 | 已接接口；Qwen需按服务核验；P | components.detection+provider | 明确进展/停滞两短片分别请求 | 返回合法风险与依据；未知或服务错误不变成低风险 | S |
| **S04** 风险序列→升级判定 | 独立可替换规则 | 已接；P | methods.policies | 风险7、8升级；7、2、8不连续升级 | 触发次数、重置计数与配置一致 | U |
| **S05** 后台筛查→有界超前 | C10/C11 | 已接；P | runtime 并发；methods决定调度 | 筛查延迟超过一个动作窗口 | 最多一个在途筛查和规定超前；无无限堆积 | C→E |
| **S06** 报警旧观测→专家新观测 | C08/C10 | 已接；P | runtime 重新采样+context | 报警来自20步，环境已到30步 | 专家得到30步状态并保留报警来源；不按旧姿态直接修复 | C→E |
| **S07** 专家输入→continue/repair/stop | C03/C28 | 已接；P | components.intervention/决策；methods分支 | 分别返回三种合法判定 | 各走唯一分支；stop无额外动作；非法组合拒绝 | C→S |
| **S08** 修复计划→有限动作原语 | C07/C09 | 已接；RoboDojo工具集合有限；P | components.actions+runtime控制 | nudge/rotate/gripper各一次；加超幅度参数 | 合法回执可追踪；超界在执行前拒绝 | U→E |
| **S09** 干预累计→次数/步数上限 | C13 | 已接；部分参数未统一暴露CLI；P | runtime计数；methods策略 | 两次修复后请求第三次 | 不超上限，报告预算原因；不能静默重置计数 | C |
| **S10** 修复完成→清除旧策略预测 | C18 | 已接；P | runtime 策略生命周期 | 缓存修复前动作，修复后继续预测 | 调用policy reset并丢旧chunk；仿真状态不reset | C→E |
| **S11** 交回策略→修复后直接复核 | 独立监督状态机 | 已接；P | methods.window_supervision | 修复后执行一个窗口，返回复核 | 绕过普通筛查；只允许continue/stop，不递归repair | C→S |
| **S12** short/full→判定历史视图 | C17 | 已接；P | memory_out.reviews | 3轮历史，各含图片与文本 | short按策略删图，full保留；不得偷偷删文本事实 | U |
| **S13** 1-shot→专家示范注入 | C19 | 已接；P | memory_in+context | 示范包含2张图，开关分别运行 | 仅指定专家看到示范；screen不继承；记来源哈希 | U→C |
| **S14** no-screener→每窗直接判定 | 复用专家流程 | 已接；P | methods；不复制runtime | 关闭筛查、打开直接判定，跑2窗 | 无screen调用，有2次judge；复核规则仍成立 | C |
| **S15** 监督关闭→纯执行基线 | C27 | 已接；P | methods条件开关 | 固定动作序列，监督开关两份配置 | 关闭后无监督调用，执行协议和总预算不变 | C→E |
| **S16** 终局/调用故障→未执行诊断 | C11/C14 | 已接；P | runtime | 筛查返回时环境已终止；再测服务超时 | 不执行迟到修复；分别记录终局与基础设施故障 | C→E |
| **S17** 监督对象替换→LLM直控被监督 | C21 | 部分；现有Window主要围绕policy；X | core 执行窗口契约+runtime适配；methods复用 | 固定LLM动作执行器替换VLA，保持同一窗口证据 | 不改变筛查/交回语义；不新增第二套Spotter业务分支 | C→E |
| **S18** 检测效果→事件级准确性 | C27 | 未接统一验收集；单轨迹不是检出率；X | analysis 离线标注/统计 | 正常、停滞、掉落三片段，各有事件时间 | 分别报告误报/漏报/延迟；不能只看最终任务成功 | A |

<a id="matrix-r"></a>
## RPent：记忆引导的原语与VLA调度

核心是把冻结策略作为可控工具，结合分层经验、反馈、探索发布与可复用配方；不同 benchmark 的参考实现能力不完全相同。

参考：RPent 0e406bb；Apache-2.0。

当前代码定位：[policy_skill.py](../openrsi/execution/skills/policy.py)、[grasp_stop.py](../openrsi/evaluation/detection/grasp_stop.py)、[corpus.py](../openrsi/memory/storage/corpus.py)、[distillation.py](../openrsi/learning/distillation/experience.py)、[grounded_plan.py](../openrsi/orchestration/agents/grounded_plan.py)、[exploration.py](../openrsi/orchestration/campaign/exploration.py)。

相关已有测试（不代表下列每行都已覆盖）：[test_layered_exploration.py](../tests/test_layered_exploration.py)、[test_native_planner.py](../tests/test_native_planner.py)、[test_frozen_terminal.py](../tests/test_frozen_terminal.py)、[test_memory_protocols.py](../tests/test_memory_protocols.py)。

| ID / 独立功能 | 复用关系 | 当前状态 / 参考 | 归属或调整 | 最小验证刺激 | 通过标准与反例 | 级别 |
| --- | --- | --- | --- | --- | --- | --- |
| **R01** 模型决策→原语/VLA工具选择 | C03/C07 | 已接；P | components.agent+methods.agent | 同任务先感知，再policy.run，再原语 | 工具顺序和子目标可追溯；无隐藏VLA自动接管 | C→S |
| **R02** 原生模型会话→持续工具对话 | C02/C05 | 部分；Codex已接，API/Claude原生形态未齐；P | integrations.providers；runtime管理会话 | 两次工具调用使用同一会话；新trial换会话 | 保留工具反馈；跨trial不能继承；原生压缩另验 | S |
| **R03** 模型上下文阈值→压缩 | C17 | 部分；SDK配置不等于触发验证；P | provider原生压缩或memory组件；不得混淆 | 低测试阈值触发一次压缩，再询问早期约束 | 确有压缩事件且关键约束保留；recent截断不是等价实现 | C→S |
| **R04** 子任务文本→冻结策略输入 | C08/C28 | 已接；P | integrations.models观测/动作布局 | 同观测分别发送抓取与放置提示 | 实际服务收到不同文本，动作维度和归一化符合权重 | S→E |
| **R05** 策略chunk→多步工具执行 | C09/C13 | 已接；P | runtime.policy_skill | 策略每次给10步，工具预算15步 | 执行10+5而非20；交回当前观测和执行前缀 | C→E |
| **R06** 下降/闭爪/抬升→抓取提前返回 | C09 | 已接；启发式不等于真抓稳检测；P | components.actions.grasp_stop | 仅下降、闭爪未抬升、闭爪后抬升三序列 | 仅满足参考判据触发；立即丢弃未执行后缀 | U→E |
| **R07** 文本目标→SAM3 mask | C28 | 已接文本；点提示在此入口未齐；P | integrations.models+components.perception | 一图含两杯，查询杯子与不存在物体 | 有效mask/置信度；未找到显式返回，不能给默认中心 | S |
| **R08** mask/深度→世界锚点 | C08 | 已接；要求校准深度；P | components.perception+benchmark camera adapter | 已知平面深度和相机位姿，加缺失深度 | 世界坐标误差在设定容差内；缺数据拒绝，不用真值补 | U→E |
| **R09** global文档→通用经验 | C16/C19 | 已接；P | memory.definition+layered_files | 写一条适用于多任务的操作教训 | 范围与证据cell保留；不自动变任务成功配方 | U |
| **R10** task-family文档→任务类经验 | C19 | 已接；P | memory协议；不靠目录名猜适用性 | 两类任务仅一类匹配适用条件 | 索引暴露范围；读/选记录可审计 | U→C |
| **R11** 成功轨迹→task-specific配方 | C14/C19 | 已接；P | memory.management.corpus | 同轨迹分别给真实成功/失败判定 | 只有成功发布动作配方；失败教训可单独保留 | U→X |
| **R12** 索引→按需文件读取 | C07/C16 | 已接；P | memory工具；context不默认全量塞入 | 两个文档，LLM只读取其一 | 真实输入仅含读取内容，记录路径和哈希 | C→S |
| **R13** 探索写入→本轮inbox隔离 | C07/C18 | 已接；P | memory.management.CorpusAccess | A写自己inbox、尝试写B和已发布正文 | 仅A草稿可写；Test全部只读 | U |
| **R14** 相同经验→证据合并 | C19 | 已接；P | memory.management | 同正文来自两个cell，再重复发布同一cell | 证据累计且幂等；重复不能虚增置信度 | U |
| **R15** 冲突经验→保留冲突版本 | C19 | 已接；P | memory.management | 相同id的两个相反建议 | 不覆盖旧正文，冲突另存并有来源 | U |
| **R16** 交互证据→结构化经验草稿 | C04/C19 | 已接；P | memory_in.distillation；调用时机归methods | 一个成功和一个失败片段，实际模型提炼 | 草稿引用本次证据；无证据可返回空，不编造经验 | C→S |
| **R17** 尝试结果→反思/发布/重试 | C14/C21 | 已接；RoboDojo外循环属于本项目扩展；P/X | methods.exploration+runtime | 第一次失败、第二次成功，attempts=3 | 失败教训可读，成功停止；真实评分控制发布 | C→X |
| **R18** 经验冻结→评测只读 | C20 | 已接；P | memory+campaign知识适配 | 冻结后新trial读回，尝试篡改正文 | 内容一致；评测结束再次校验；不累计测试经验 | C→X |
| **R19** 分割与动作证据→相对计划 | C19 | 已接；动作分支真实覆盖不全；P | memory_in.grounded_plan | 记录segment/back_project/move；另给缺分割轨迹 | 前者生成对象相对偏移；后者拒绝，不猜锚点 | U→E |
| **R20** 冻结相对计划→无在线任务规划重放 | C08/C20 | 已接；已有抓取实测；P | components.agent.grounded_plan+runtime | 目标平移5cm，重放同一配方 | 重新感知后按偏移执行；在线任务规划调用为0，定位VLM调用单独记录 | C→E |
| **R21** 目标丢失/抓取失败→配方重试 | C11/C15 | 部分；真实复杂分支未验；P | grounded_plan方法状态+perception组件 | 首轮目标丢失后重现；持续丢失 | 有界重试或中止；不能重复旧绝对坐标 | C→E |
| **R22** 跨任务经验→新任务复用 | C21/C22 | 部分；Campaign机制有，迁移收益未验；P/X | methods.campaign+memory适用范围 | A任务产生通用经验，B任务读取；再跑无经验B | 证明读取与调用变化；收益需配对多seed，不靠单例 | X/A |
| **R23** 参考权重/原语→官方条件对齐 | C01/C26/C27 | 部分；不等于所有bench均验收；P | config+integrations；保持权重清单 | Pi0.5指定checkpoint+SAM3+匹配状态动作布局 | 健康检查和一短chunk都通过；错误布局明确拒绝 | S→E |

<a id="matrix-b"></a>
## RoboProbe：关节/末端规划

核心是明确动作表示与编译执行链路；它不是必须带自进化的方案。不能把动作接口差异解释成仅仅不同memory。

参考：RoboProbe 3c0bc68；Apache-2.0。

当前代码定位：[motion_planning](../openrsi/execution/policies/motion)、[joint_targets.py](../openrsi/robotics/motion/joint_targets.py)、[cartesian.py](../openrsi/robotics/motion/cartesian.py)、[motion](../openrsi/integrations/benchmarks/motion)、[motion_planning](../openrsi/runtime/hosts/motion)。

相关已有测试（不代表下列每行都已覆盖）：[test_roboprobe_joint.py](../tests/test_roboprobe_joint.py)、[test_roboprobe_eef.py](../tests/test_roboprobe_eef.py)、[test_roboprobe_embodiment.py](../tests/test_roboprobe_embodiment.py)、[test_motion_recording.py](../tests/test_motion_recording.py)。

| ID / 独立功能 | 复用关系 | 当前状态 / 参考 | 归属或调整 | 最小验证刺激 | 通过标准与反例 | 级别 |
| --- | --- | --- | --- | --- | --- | --- |
| **B01** 机械臂规格→具名关节动作空间 | C08 | 已接；P | core.motion+benchmark adapter | 重排14个通道标签，给左右臂目标 | 按名字映射而非硬编码索引；缺标签拒绝 | U |
| **B02** 关节目标→限速插值路径 | C09 | 已接；P | components.actions.joint_targets | 一关节从0到0.2，限速固定 | 轨迹终点正确且相邻差不超限；其他关节保持 | U→E |
| **B03** 模型关节调用→真实闭环反馈 | C03/C09 | 已接；真模型关节模式需单独验收；P | methods.motion_planning+runtime | 模型发一个小关节动作，再读取结果 | 反馈包含真实步数和新状态；不把末端模式成功当此项通过 | S→E |
| **B04** 末端位置/角度→目标位姿 | C08 | 已接；P | components.actions.cartesian | 已知pitch/roll/yaw组合及单位错误 | 正逆变换误差可界定；度/弧度不能静默混用 | U |
| **B05** 抓取点位姿→法兰位姿 | C08 | 已接；P | 组件几何+机器人标定 | 工具长度0.1m、两种朝向 | 偏移随工具坐标旋转；不能固定世界z减0.1 | U→E |
| **B06** 末端目标→原生规划器路径 | C28/C09 | 已接；依赖cuRobo；P | integrations.benchmarks.motion | 可达、不可达目标各一个 | 可达返回有时序路径；不可达回传规划错误且零控制 | S→E |
| **B07** 规划路径→控制频率重采样 | C09 | 已接；P | components.actions | 源路径3点，目标控制频率固定 | 不跳过终点，速度连续约束满足；不虚构执行步 | U |
| **B08** 双臂不同路径→同步执行 | C10 | 已接；P | components.actions+runtime | 左3步右5步，未动一臂保持 | 同步结束且保持测量状态；不使用全零默认姿态 | U→E |
| **B09** 到达目标→末尾夹爪动作 | C09/C15 | 已接；P | 动作编译组件 | 移动后闭爪；规划失败时请求闭爪 | 成功按规定顺序；失败不得越过到达条件直接闭爪 | C→E |
| **B10** 图像历史→近期图像窗口 | C17 | 已接；语义不同于ICL anchor；P | memory_out.recent_images | 4轮图像，保留最近2轮 | 旧普通图像省略，文字和工具反馈仍在 | U |
| **B11** 示范/等待帧→受保护图像 | C17/C19 | 已接；P | memory_out+memory_in.demonstrations | 普通帧、示范帧、等待观察帧混合 | 裁剪仅影响指定普通帧；示范来源可追踪 | U |
| **B12** 文字/HDF5示范→上下文 | C19 | 已接；不支持旧transcript导入为要求；P | memory_in.motion_demonstrations | 1条显式示范；缺文件/错相机名 | 合法格式可读；异常明确失败，不偷用旧runs | U→C |
| **B13** 非法/空模型输出→有界修复 | C03/C11 | 已接；P | provider语法适配+methods重试 | 空输出、错工具、合法输出序列 | 全局调用预算计入重试；成功仅执行一次 | C→S |
| **B14** 等待观察→时间推进与采样 | C09/C13 | 已接；任务协议需明确；P | 方法选择wait；runtime控制时间 | 要求等待N步，中间按固定间隔采图 | 物理时间推进真实记账；不能靠睡眠冒充仿真步 | C→E |
| **B15** 模型停止→零步终止/显式保持 | C09/C14 | 已接，两种选项需分条件；P | runtime停止机制+config | 默认停止与显式hold各一次 | 默认0步；hold真实记1步，不能混入同一实验条件 | C→E |
| **B16** 关节/末端/增量→公平对照 | C27 | 部分；统一统计对照待做；X | config+analysis | 同场景同模型，分别三个动作接口 | 提示、控制频率、预算差异均披露；不能只标不同ICL | X/A |

<a id="matrix-h"></a>
## HexaShell：通用工具与代码控制

新版为通用工具+持久cells+可选人工审核skill；旧版TaskTools的任务工具进化必须单独标识，不能用新版在线修正冒充。

参考：新版e0190dd；旧版d1a2a24；Apache-2.0。

当前代码定位：[robot_cells.py](../openrsi/execution/tools/robot_cells.py)、[multiview](../openrsi/robotics/perception/multiview)、[pose_control](../openrsi/robotics/motion/pose_control)、[image_window.py](../openrsi/memory/context/image_window.py)、[robot_cells.py](../openrsi/orchestration/workflows/robot_cells.py)、[cell_kernel](../openrsi/execution/code/kernel)。

相关已有测试（不代表下列每行都已覆盖）：[test_integration.py](../tests/robot_cells/test_integration.py)、[test_vision.py](../tests/robot_cells/test_vision.py)、[test_motion.py](../tests/robot_cells/test_motion.py)、[test_stops.py](../tests/robot_cells/test_stops.py)、[test_llm.py](../tests/robot_cells/test_llm.py)、[test_hexashell_workflow.py](../tests/test_hexashell_workflow.py)。

| ID / 独立功能 | 复用关系 | 当前状态 / 参考 | 归属或调整 | 最小验证刺激 | 通过标准与反例 | 级别 |
| --- | --- | --- | --- | --- | --- | --- |
| **H01** 模型python回复→持久cell执行 | C03/C12/C29 | 已接；P | methods.robot_cells+runtime.cell_kernel | 第一轮x=2，第二轮print(x+1) | 输出3；一轮可执行多个工具，不能每轮重建namespace | C→S |
| **H02** cell异常→反馈与修正 | C15 | 已接；P | 工具异常组件；重试顺序归methods | 故意变量错误，下一cell修复后继续 | 已产生动作不撤销、不重放；异常可见，后续代码按协议停止 | C→E |
| **H03** goto→末端运动 | C08/C09 | 已接；RoboDojo标定；P | components.actions.pose_control+runtime | 单臂小平移与另一臂保持 | 终点/姿态误差可测，回执与控制步一致 | U→E |
| **H04** gripper→夹爪开合 | C09 | 已接；P | 动作组件+机器人适配 | 指定左臂开合，右臂不动 | 只有目标夹爪改变；单位与开度范围校验 | C→E |
| **H05** home→回参考姿态 | C09 | 已接；P | 机器人配置+动作组件 | 偏离home后请求单臂home | 正确臂回位；另一臂保持；无隐式环境reset | C→E |
| **H06** wait→真实等待动作 | C09/C13 | 已接；P | runtime控制 | wait(3)，并给0/负数等边界 | 真实推进3步；非法请求按合同处理，不当作计算等待 | C→E |
| **H07** find文本提示→候选mask | C28；R07共享分割服务 | 已接多候选；P | integrations.sam3+perception | 图中两同类对象，文本查询 | 返回可区分候选；不擅自把第一个当唯一目标 | S |
| **H08** find点/框提示→指定对象 | C28 | 已接；与RPent文本入口不等价；P | perception提示协议+SAM3适配 | 同图给点击点、正负点、框各一组 | 目标随提示改变；越界坐标明确拒绝 | U→S |
| **H09** measure多视图→3D位置/尺寸 | C08 | 已接；P | components.perception.multiview | 两相机看已知尺寸方块，再只保留一个相机 | 多视图误差达设定容差；单视图弱估计明确标注 | U→E |
| **H10** 机器人遮挡→可见物体轮廓 | 独立感知组件 | 已接；P | perception.robotmask | 夹爪遮住目标、目标接近机械臂两组 | 剔除机械臂轮廓；不能抹掉全部目标并返回高置信度 | U→E |
| **H11** 轮廓/深度→物体边缘与高度 | 独立感知组件 | 已接；依赖相机能力；P | perception.hull/rim/depth | 碗口宽于底部、视角退化各一组 | 区分rim/foot；退化时报告高度不确定 | U |
| **H12** to_world→像素反投影 | C08；R08可共享接口 | 已接，几何策略不同；P | perception几何+camera adapter | 给已知平面高度或双视图匹配点 | 坐标在容差内；未给必要几何时不伪造深度真值 | U→E |
| **H13** to_pixel→世界点投影 | C08 | 已接；P | components.perception | 已知世界点→像素→反投影 | 闭环误差有界；相机后方点按合同拒绝或标记 | U |
| **H14** look→带标注/裁剪反馈图 | C04/C05 | 已接；P | perception图像加工；runtime附件 | 指定crop、mask、网格、三图拼接 | 标注对应原坐标；反馈图片实际进入下一次模型请求 | U→S |
| **H15** image→原始相机图像 | C08 | 已接；P | benchmark观测适配 | 读取三相机同一步图像 | 像素色序与步数正确；不偷偷渲染推进物理 | U→E |
| **H16** camera→公开相机参数 | C08 | 已接；P | benchmark camera adapter | 请求各相机内外参 | 坐标约定明确；未知相机报错，不返回默认相机 | U |
| **H17** task/state→任务与当前本体状态 | C08/C13 | 已接；P | runtime只读观测+工具接口 | 执行前后各查state并读task | 状态随真实动作变化；不泄漏隐藏评分或场景答案 | C→E |
| **H18** things→已测对象跟踪 | 独立对象记忆；可复用到其他agent | 已接；P | components.perception.scene；不塞进长期经验 | 测量对象后移动并再次观测 | 身份更新依据可见证据；不把旧位置视为当前事实 | U→E |
| **H19** goto dry_run→可达性/路径检查 | C09 | 已接；P | 动作编译组件；runtime禁止提交控制 | 同目标先dry_run再真实goto | dry_run零步、无仿真状态改变；结果不宣称已到达 | U→E |
| **H20** 接触/净空设置→运动策略 | 独立运动参数 | 已接；不同motion版本需分条件；P | components.actions.pose_control | 同目标分别普通、gentle/contact配置 | 控制差异可解释；不会把接触失败吞成成功 | U→E |
| **H21** 不可执行→NotExecuted | C09/C15 | 已接；P | core.robot_errors；工具抛出，runtime记录 | IK失败后紧接一个危险后缀动作 | 0步并中止cell后缀；诊断不进机器人训练帧 | C→E |
| **H22** 运动受阻→Blocked | C15 | 已接；P | 动作反馈组件+runtime | 执行前缀后人为受阻夹具 | 保留真实前缀，停止后续动作；不能记成完全未执行 | C→E |
| **H23** 抓持掉落→Dropped | C15 | 已接；P | 抓持/运动监测组件 | 成功抓持后观测目标脱离 | 触发掉落反馈，取消后缀；静态夹爪闭合不能当持物证据 | U→E |
| **H24** 图像数/字节阈值→窗口裁剪 | C17 | 已接；P | memory.image_window | 初始固定3图+多轮图，分别触发数量/字节上限 | 删最早非固定图至低水位；文字/tool结果不删 | U |
| **H25** 历史图片变化→provider签名修整 | C03/C17 | 已接Anthropic相关处理；P | provider协议处理与memory选择应拆开 | 裁剪带签名thinking后的图片 | 无效签名块不回传；未受影响历史不乱删 | U→S |
| **H26** 显式skill/score文件→提示条件 | C19/C26 | 已接；默认无经验；P | memory_in+config；不能自动按任务搜历史 | 同任务带/不带文件，记录SHA-256 | 未指定不加载；skill与公开评分说明分别标记 | U→C |
| **H27** 历史轨迹→skill草稿与人工审核 | C19；R16可复用提炼接口 | 未接完整链路；公开描述非全流程脚本；D | memory_in生成草稿；methods管理审核发布 | 2个开发片段→1条草稿→显式审核记录→冻结 | 拒绝未审稿进入正式条件；不把当前实现说成自动自进化 | C→X |
| **H28** 旧TaskTools失败→优化任务工具 | 与新版在线cell修正不同 | 缺源；固定旧版明确未含进化循环；U | methods外层优化；components代码修订；runtime隔离 | v0失败→修订v1→同开发场景重评→保留版本 | 只可验证自有扩展；不能据工具成品声称复现官方优化器 | X |
| **H29** Shell会话→robo命令执行 | C10/C29 | 已接另一执行范式；P/D | methods.shell_commands+runtime.hexashell | 外部agent发两条命令并读取结果文件 | 执行顺序和公开事件可审计；不等价于新版14工具 | C→S |
| **H30** Shell公开事件→训练证据边界 | C23/C24 | 部分；完整内部请求不暴露；X | integrations.provider；runtime记录可见证据 | 只有公开事件、没有实际输入payload | 保留原始事件但不合成虚构完整对话样本 | C |
| **H31** 同14工具→其他机器人/benchmark | C08/C21 | 部分；当前端到端主要RoboDojo；P | integrations机器人适配；保留通用算法 | 换单臂benchmark执行look+goto+gripper | 工具语义保持；相机/机械臂常量不留在通用算法 | C→E |

<a id="matrix-p"></a>
## PyRUA-Lean：Python机器人代理

在线代码循环、冻结任务程序评测、训练后的Coder模型是三种不同能力；不能把后两者都称作在线cells已经支持。

参考：PyRUA-Lean a8ed9fa；Apache-2.0。

当前代码定位：[python_cells](../openrsi/execution/code/primitives)、[x5_kinematics.py](../openrsi/robotics/motion/x5_kinematics.py)、[rgb_geometry.py](../openrsi/robotics/perception/rgb_geometry.py)、[code_dialogue.py](../openrsi/orchestration/workflows/code_dialogue.py)、[native_policy](../openrsi/execution/code/native)、[code_chat.py](../openrsi/integrations/providers/code_chat.py)。

相关已有测试（不代表下列每行都已覆盖）：[test_pyrualean.py](../tests/test_pyrualean.py)、[test_empty_defaults.py](../tests/test_empty_defaults.py)、[test_execution_layers.py](../tests/test_execution_layers.py)。

| ID / 独立功能 | 复用关系 | 当前状态 / 参考 | 归属或调整 | 最小验证刺激 | 通过标准与反例 | 级别 |
| --- | --- | --- | --- | --- | --- | --- |
| **P01** Python API定义→模型工具说明 | C03/C07；H01共享执行契约 | 已接；P | components.tools签名+context | 公开方法与一个私有_backend方法 | 提示只展示公开API；不让模型绕开机器人边界 | U |
| **P02** python/finish→代码对话循环 | C03；H01 | 已接；P | methods.code_dialogue | 1次python后finish，再给未知工具 | 正确回填结果并结束；未知工具不执行任意代码 | C→S |
| **P03** 持久namespace→跨轮函数复用 | C12；H01 | 已接，另一cells实现需契约比较；P | runtime cell会话；组件不拥有子进程 | 第一cell定义helper，第二cell在循环里调用3次 | 函数保留，工具实际调用3次，不能按LLM次数计动作 | C |
| **P04** 代码内循环→少轮模型执行多动作 | C13 | 已接；P | methods调用语义+runtime记账 | 一次模型返回for循环，执行3次运动 | 只1次LLM调用但每次动作独立记录；失败立即中断后缀 | C→E |
| **P05** 按需show→下一轮图像 | C04/C17 | 已接；P | context.code_policy+memory图像策略 | 同cell分别不show与show两相机 | 仅按配置附图，图片对应执行后的状态 | C→S |
| **P06** RGB受限观测→策略输入 | C08；不同于RPent深度模式 | 已接RoboDojo RGB baseline；P | integrations.benchmarks.observations | 在源观测放深度/真值/隐藏评分诱饵字段 | 策略收三RGB和公开状态；诱饵全部不可见 | U→C |
| **P07** segment→文本目标mask | C28；H06/R07 | 已接；P | SAM3 adapter+perception | 真SAM3分割1张物体图；再请求不存在目标 | 有真实推理证据；空mask清晰，不能替身结果算接通 | S |
| **P08** RGB locate→几何定位 | C08；不强行复用深度反投影 | 已接；P | components.perception.rgb_geometry | 已知几何合成图与真实平面物体 | 位置误差在声明容差内；只使用RGB假设，不读真值 | U→E |
| **P09** back_project→RGB场景点估计 | C08 | 已接RGB重载；P | perception+robot adapter | 桌面像素、物体像素、无几何约束三组 | 结果带假设/来源；不能把平面估计当测得深度 | U |
| **P10** move_to→IK关节控制 | C09；H03/I13可共享底层 | 已接；P | components.actions.x5_kinematics+runtime | 小位移、越界、奇异附近三组 | 只执行可行前缀；坐标与关节顺序验证 | U→E |
| **P11** set_gripper→夹爪动作 | C09；H04 | 已接；P | 动作组件+robot adapter | 左/右夹爪分别开合 | 仅目标臂变化；整数开关与连续开度按协议处理 | C→E |
| **P12** home→回位原语 | C09；H05 | 已接；P | 机器人配置+动作组件 | 单臂回位与双臂回位 | 实际步数、目标臂正确；不是重置任务 | C→E |
| **P13** 策略socket→宿主主线程执行 | C10/C11 | 已接；P | integrations.transport+runtime.native_policy | 连续命令、重复命令、延迟响应 | 不重放动作；大数组传输校验；只有宿主驱动物理 | C→E |
| **P14** EpisodeFinished→停止后续cell动作 | C14/C15 | 已接；P | core结果+runtime | cell循环中第2步环境终止 | 第3步不执行；保留终局前输出与真实2步 | C→E |
| **P15** 非合作代码→超时回收 | C11/C29 | 已接；不等同恶意代码安全沙箱；P | runtime隔离执行 | while True；另一个正常cell | 死循环有界终止且不静默重启丢状态；正常cell不误杀 | C |
| **P16** 固定任务Python→无模型评测 | C20；不是在线推理 | 未接；官方已公开程序和评测入口；P | methods固定程序执行+runtime；程序作为外置产物 | 外置短程序执行2步；LLM服务设为不可用 | 仍执行且LLM调用0；不把54任务程序打进核心包 | C→E |
| **P17** 候选程序→离线修订与选择 | C19/C21；H28类似但不同算法 | 缺源；固定版本未定位完整生成管线；U | methods优化策略+components程序修订 | v0失败、v1通过开发集；拒绝更差v2 | 记录版本/反馈/选择；无参考只能标自有扩展 | X |
| **P18** 在线代码→其他benchmark原语适配 | C08/C21 | 部分；迁入限RoboDojo baseline；P | integrations；不要复制整套方法库 | LIBERO短cell读取+一步动作 | 观测/动作/终局符合相同公开API；拒绝不支持原语 | C→E |
| **P19** Coder checkpoint→本地小模型推理 | C01/C28 | 未验专用模型；通用HTTP接入不算验收；P | integrations.models/providers | 固定Coder版本加载后真图文工具调用一次 | 输出可解析python工具；记录checkpoint与parser配置 | S |
| **P20** GRPO训练→更新Coder参数 | 与PyRUA-RSI固定程序不同 | 训练代码待定位；论文v2 §5/附录J已描述算法与配置；D | 外部训练集成；methods可调用训练阶段 | 小规模真实group rollout与GRPO全参数更新，验证新checkpoint推理 | 必须记录reward、采样、优化配置；LoRA跑通不是GRPO复现 | X/A |
| **P21** 在线/离线/Coder→独立实验条件 | C27 | 部分；统一条件清单需补；X | config+analysis | 三种条件同任务与输入权限 | 分别标模型是否调用/参数是否改变/程序是否预生成 | U→A |

<a id="matrix-e"></a>
## EMERGE：计划、专家与模型策略协同

原版重点不只是同步verifier：还包含主线计划协议、专家隔离、异步视觉中断、工具/策略调度与候选搜索。通用栈不等价于原版计划语义。

参考：EMERGE d6d0a2e；已记录Apache文本与元数据冲突。

当前代码定位：[subgoal.py](../openrsi/evaluation/verification/subgoal.py)、[plan_stack.py](../openrsi/orchestration/planning/state.py)、[planning.py](../openrsi/execution/tools/planning.py)、[planning.py](../openrsi/orchestration/planning/tools.py)、[candidates.py](../openrsi/execution/actions/candidates.py)、[candidate_loop.py](../openrsi/execution/actions/candidates_run.py)、[emerge.py](../openrsi/orchestration/workflows/emerge.py)。

相关已有测试（不代表下列每行都已覆盖）：[test_native_methods.py](../tests/test_native_methods.py)、[test_planning.py](../tests/test_planning.py)、[test_execution_layers.py](../tests/test_execution_layers.py)、[test_native_methods_recording.py](../tests/test_native_methods_recording.py)。

| ID / 独立功能 | 复用关系 | 当前状态 / 参考 | 归属或调整 | 最小验证刺激 | 通过标准与反例 | 级别 |
| --- | --- | --- | --- | --- | --- | --- |
| **E01** 任务→主线子目标与完成条件 | C19 | 部分；通用PlanStack无完整主线计划；P | 计划定义归core/components；拆解策略归methods | 两子目标各带done_criterion，尚未执行 | 计划可持久化且指针指向第1项；不是仅压入两个嵌套goal | U→C |
| **E02** new_mission/progress/replan→合法变更 | 独有计划协议，可泛化 | 未接完整参考状态机；P | components计划校验；methods选择更新类型 | progress改子目标文本；replan保留同目标却减少retry | 按原规则拒绝；完成项不能借progress变回未完成 | U |
| **E03** 主线pointer→下一目标 | E01/E02 | 未接完整语义；P | components计划状态 | 第1项done，第2项pending；提前把pointer越过尾部 | 仅前者正常推进；未全done或有恢复分支时拒绝越尾 | U |
| **E04** 恢复branch→暂停与返回 | C19 | 部分；通用push/resolve已接；P | components.planning.state | 主任务→抓取→重定位恢复→完成恢复 | 返回抓取，父目标未自动完成；与官方branch字段对照 | U→C |
| **E05** 计划版本→验证结果绑定 | C05/C10 | 未接参考的完整绑定；P | core验证证据引用+runtime匹配 | 对revision A发验证，期间切到B | A结果不能推进B；保留迟到结果诊断 | C |
| **E06** workspace skill→按能力/要求加载 | C19/C26 | 已接基础加载；P | memory_in.skill_documents | 同名用户skill覆盖通用说明，缺必要能力另一skill | 显式覆盖可追踪；缺依赖的skill不静默启用 | U |
| **E07** 当前机器人状态→每步重新读取 | C08/C16 | 已接基础观测；原文档协议未等价；P | context+runtime | 动作后读一次旧状态、一次新状态 | 规划使用新观测；旧状态有revision，不冒充实时 | C→E |
| **E08** 定位任务→独立object-location专家 | C02/C12 | 未接完整专家流程；P | methods委托；components定位；runtime独立上下文 | 主agent只发对象描述，专家返回定位证据 | 专家工具集只含定位；不继承全部主会话或执行机器人动作 | C→S |
| **E09** SAM3/VGGT→对象3D定位与细化 | C28；H08仅可复用局部算法 | 未接该组合；已有SAM3不等价；P | integrations模型+components.perception | 同对象多视图→候选mask→点云→pose/refine | 模型都真接通；定位含不确定性，缺视图不伪造姿态 | S→E |
| **E10** 物体几何→attach/碰撞几何 | 独有几何辅助能力 | 未接完整参考；P | components几何+benchmark planner adapter | 抓持前后附着同一对象，再释放 | 碰撞模型随状态变化；无真实attach证据不能永久附着 | U→E |
| **E11** 子目标→可视谓词验证 | C02/C04 | 部分；当前仅passed/failed/unknown简化版；P | components.detection/verification；流程移至methods | 复合目标含位置和开闭状态，仅一项满足 | 不能整体passed；unknown不能当成功 | C→S |
| **E12** 动作执行后→同步验证与恢复计数 | C13；S07类似但目标语义不同 | 已拆为SubgoalVerifier与VerifiedAgentWorkflow；P | methods控制时机；component只判断 | read工具后不验证，motion后验证；连续unknown超预算 | 验证调用与恢复次数准确；预算停止不宣称任务失败已证实 | C→E |
| **E13** 执行中图像→异步视觉中断 | C10/C11；S05可复用机制 | 未接原版；P | methods中断策略+runtime监控/队列 | 长动作中连续两次可见已达目标 | 中断对应action，实际步数正确；服务超时不误中断 | C→E |
| **E14** 多个专家请求→并发与汇合 | C02/C10 | 未接通用方法级专家调度；P | methods分支/汇合+runtime任务执行 | 定位慢、验证快；交换返回顺序 | 结果归对应任务；机器人控制仍唯一；取消能回收两支 | C |
| **E15** 阶段文字→VLA执行预算 | C28；R04/R05 | 部分；通用policy.run可用，参考阶段语义未齐；P | methods阶段选择+policy工具 | 完整任务含抓取放置，当前phase只抓取 | 模型服务收到正确phase和预算；一次调用不擅自吞掉后阶段 | S→E |
| **E16** 任务/阶段→WAM conditioning模式 | C28 | 未接EMERGE完整模式锁定；P | config+integrations模型协议 | task、phase、task_with_phase三模式 | 精确记录送入模型文本；agent不能修改评测锁定模式 | U→S |
| **E17** WAM观测→K条动作与未来帧 | C28；现有CandidateBatch可复用 | 部分；有候选基础，未完整接EMERGE；P | integrations.models+core候选合同 | K=2、固定seed、两相机当前观测 | 返回2组动作、种子和未来帧；缺候选或错维拒绝 | S |
| **E18** 未来帧→Robometer进度评分 | C28 | 未接EMERGE实际评分服务；P | integrations评分模型+components评分归一 | 给同任务两组预测末帧 | 返回有限score及model_id、final-frame语义；value head不是替代证明 | S |
| **E19** 候选分数→局部best-of-N | E17/E18；已有candidate_loop | 部分；通用argmax已有，需协议一致；P | components.actions.candidates；禁止再写一套选择器 | 分数0.2/0.8/0.8，种子顺序固定 | 选第2候选，同分选先出现者；错seed/NaN拒绝 | U→C |
| **E20** 被选chunk→前缀执行再观察 | C09/C13；R05 | 部分；现有循环可复用；P | methods决定重规划；runtime执行 | 预测32步，先执行16，观察改变后再预测 | 未选候选与剩余前缀不执行；下一次用新观测 | C→E |
| **E21** 几何运动↔VLA/WAM→控制权切换 | R04/R05；C10 | 部分；缺参考的几何/抓持门控；P | methods选择；components判断门控 | 无定位不做定向rule move；已抓稳后可粗搬运 | 动作与证据匹配；每次交回刷新状态，不重复旧动作 | C→E |
| **E22** 上下文超阈值→长期记忆合并 | C16/C17/C19 | 未接EMERGE参考consolidator；P | memory_in压缩+memory_out；methods触发 | 低阈值触发一次合并，随后查询旧约束 | 按完整user-turn边界处理；合并失败不推进offset或丢原历史 | U→S |
| **E23** 会话重载→计划/记忆/历史恢复 | C12/C18 | 部分；计划可反序列化，完整session未接；P | runtime会话恢复；memory持久化 | 保存状态后新进程恢复，只读审查 | 数据一致；不自动重放已执行机器人动作 | C |
| **E24** 通用plan.imagine→预测评分服务接口 | C28 | 已接接口；非官方模型搜索验收；X | components.tools+runtime.planning | 注入两候选，返回不同评分，再取消中途请求 | 返回选中项和predicted=true；实际控制步0 | C→S |
| **E25** 多步想象树/技能自动提取→新研究方法 | C19/C21 | 扩展；不能从best-of-N推断原版必须有树搜索；X | methods新工作流+components提炼 | 深度2候选树，明确节点预算和价值规则 | 需先定义新算法与参考；不得称官方未迁入的既定树搜索 | X/A |

<a id="matrix-v"></a>
## EmbodiedEvo：Playground知识与独立Test

固定版本公开协议：一个固定Playground场景允许重置并积累知识，冻结后采样多个Test场景；每个Test全新且不互相学习。跨任务自适应探索是扩展。

参考：EmbodiedEvo 689a09b；源码可见但项目级许可未选定。

当前代码定位：[code_session.py](../openrsi/execution/code/session.py)、[workspace.py](../openrsi/memory/knowledge/workspace.py)、[campaign.py](../openrsi/orchestration/campaign/runner.py)、[campaign_knowledge.py](../openrsi/memory/knowledge/publication.py)、[embodied_evo.campaign.yaml](../openrsi/config/embodied_evo.campaign.yaml)。

相关已有测试（不代表下列每行都已覆盖）：[test_native_methods.py](../tests/test_native_methods.py)、[test_native_methods_recording.py](../tests/test_native_methods_recording.py)、[test_campaign.py](../tests/test_campaign.py)。

| ID / 独立功能 | 复用关系 | 当前状态 / 参考 | 归属或调整 | 最小验证刺激 | 通过标准与反例 | 级别 |
| --- | --- | --- | --- | --- | --- | --- |
| **V01** 提交代码→持久Python与同一场景 | C12/C29；H01/P03 | 已接独立实现；非复制原执行器；P/L | runtime.cell_kernel；PersistentCodeSession执行显式权限 | 两cell定义/调用helper，中间读取状态 | 变量保留且仿真未换场景；只用允许的公共原语 | C→E |
| **V02** get_instruction→原生任务文字 | C08 | 已接；P/L | benchmark adapter+只读工具 | 两任务分别读instruction | 来源是环境任务；不混入隐藏成功答案 | C→E |
| **V03** get_observation→原始视觉与本体状态 | C04/C08 | 已接；P/L | benchmark codec；不用第二模型概括替代 | 同一步含相机和关节，代码请求观测 | 实际图像可用；无额外LLM总结才允许下一步 | C→E |
| **V04** step(action)→单步控制与反馈 | C09/C15 | 已接；P/L | runtime+benchmark动作schema | 合法action、错维度、终局后动作 | 合法只执行1步；非法/终局后不执行 | C→E |
| **V05** Playground reset→同场景重置 | C18；与新Trial不同 | 未接；当前明确NotImplemented；P/L | runtime场景生命周期+benchmark reset | x=7，控制3步后reset再读x | x仍7、同场景恢复；动作额度重置，cell次数和总时间不归零 | C→E |
| **V06** reset→连续可解释机器人记录 | C09/C25 | 未接同场景reset记录衔接；P/L | runtime recorder分episode；不伪造连续物理轨迹 | 同一Playground两段各2步，中间reset | 两段分别计步/视频；reset不是机器人动作，跨段不插假过渡 | C→E |
| **V07** 交互经验→可复用Python Skill | C19；R16可共享提炼机制 | 部分；可写文件，自动提炼/触发未完整串联；P/L | memory_in生成代码产物；methods选时机 | 从一次成功抓取抽取helper与使用条件 | 新会话能加载调用；不得引用旧进程变量/绝对临时路径 | C→X |
| **V08** 失败/限制→文本Lesson | C19 | 部分；知识工具有，生成质量未验；P/L | memory_in提炼+memory协议 | 一次失败与恢复证据，生成一条lesson | 包含适用条件/证据/未证实假设；不能把失败写成成功 | C→S |
| **V09** 代码与Lesson→限定知识工作区 | C07/C19 | 已接；P/L | components.memory.WorkspaceKnowledge | 写skills/a.py、lessons/a.md、private/secret三项 | 前两者可转移，第三者拒绝；越界和symlink拒绝 | U |
| **V10** 任务终止→收尾知识整理 | C14/C19 | 部分；当前环境终止会结束内层Agent；P/L | methods定义收尾阶段；runtime禁止额外动作 | 任务最后一步成功后请求总结并写一条lesson | 可记录真实总结调用，控制步不增加；结束前未写知识不能直接报迁移成功 | C→X |
| **V11** Playground结束→宿主冻结知识 | C20 | 已接通用Campaign冻结；P/L | runtime生命周期；组件负责快照 | skills/lessons各1文件，加变量、日志和submission | 只冻结两类知识；不转移程序内存、当前会话或日志 | C→X |
| **V12** 冻结后→采样并封存Test场景 | C22 | 未接原版；当前为预声明列表；P/L | methods采样+runtime封存 | 先冻结v1，再抽2个非Playground seed | 测试名单生成/使用顺序有证据；重启名单不变 | X |
| **V13** Test场景→全新agent/workspace/simulator | C12/C21 | 已接通用机制；原版全部隔离条件未齐；P/L | runtime TrialExecutor+隔离适配 | A写marker与内存变量，Test再查 | Test仅有冻结知识，无marker/变量/旧仿真状态 | C→X |
| **V14** Test知识→只读加载 | C20 | 已接接口与哈希校验；P/L | memory协议+runtime | Test读skill后试写/替换hash | 读成功；写无能力；篡改被检测，不能重新计算hash掩盖 | U→X |
| **V15** Skill文件→新Test内显式执行 | C07/C19 | 部分；目前读内容后交cell，无原版include接口；P/L | components.tools加载契约+runtime | 读helper后在新namespace调用 | 函数确来自冻结版本；路径可迁移，不需要Playground工作区 | C→X |
| **V16** Test reset请求→拒绝 | C07/C18 | 已接；P/L | runtime方法阶段约束 | Test代码调用reset，再观察步数 | 执行前拒绝，环境完全不变 | C→E |
| **V17** Test内修正→允许局部适应 | C15；H02/P02 | 已接在线cell；与跨Test学习不同；P/L | methods内层+runtime | Test首cell变量错，第二cell修复 | 可在同一Test继续；结果不写回冻结知识 | C→E |
| **V18** 多个Test→知识不可串写 | C12/C20 | 已接基础；跨Test隔离需完整验收；P/L | runtime新会话+memory固定快照 | Test1产生临时helper，Test2查找它 | Test2看不到；两者读取同一知识hash | C→X |
| **V19** Test-only baseline→无知识对照 | C27 | 未接自动成对构建；可手工配置；P/L | config+methods评测流程+analysis | 同2个封存场景分别带/不带知识 | 保持模型/工具/recipe一致；不让测试经验回流 | X/A |
| **V20** 公开recipe→显式先验条件 | C26/C27 | 部分；默认不附带，需记录差异；P/L | config+assets；不是自动学习产物 | 同任务recipe on/off两配置 | 明确两组先验；不把官方默认有recipe的结果作无先验基线 | U→X |
| **V21** 中断恢复→不重跑已结束Test | C11/C27 | 未接原版resume；当前拒绝复用输出；P/L | runtime ledger+methods恢复策略 | 2个Test完成1个后中断，恢复进程 | 使用原场景计划，已完成/失败不静默重试 | C→X |
| **V22** 跨场景统计→失败分母与迁移结果 | C27 | 部分；Campaign只有基本成功率；P/L | analysis；runtime保留错误分类 | 正常失败、模型错误、基础设施故障各1个 | 明示纳入/排除规则与重跑原因；不能只统计有效成功 | U→X/A |
| **V23** 自动跨任务探索→更通用知识库 | C19/C21/C22 | 扩展；非该固定版本原版必需；X | methods新采样策略+memory适用范围 | A/B不同任务生成通用helper，在未见C任务测试 | 任务集合/先验隔离；只有接口跑通不能称跨任务收益 | X/A |


## 架构定位如何验收

同一功能同时做行为验证和边界验证。若行为正确但必须导入某论文的runtime、硬编码另一benchmark或跳过统一记录，则只通过行为部分。

| 审查点 | 当前表现 | 调整建议 | 最小架构验证 |
| --- | --- | --- | --- |
| 验证/恢复流程 | `SubgoalVerifier.verify`判断；`VerifiedAgentWorkflow`控制验证时机和恢复预算 | 已使用DecisionPreparation协议；时机/分支在methods，资源与取消在runtime | 同一组输入/固定verifier替换两种workflow，验证次数不同但记录/权限一致 |
| 计划状态 | 通用PlanStack已有，但没有原版主线协议 | 在core定义可序列化计划/证据引用，components校验状态，methods选择progress/replan；JSON可以不同，语义须等价 | 独立校验器拒绝修改已完成主线与减少retry；无仿真依赖 |
| WAM候选能力 | `CandidateBatch/candidate_loop`与新`plan.imagine`并存，评分语义不同 | 统一候选、预测与评分来源契约；保留value-head/Robometer两种评分适配，避免第三套argmax | 同一候选fixture经两后端，种子/动作/来源完整，只有执行器能提交动作 |
| 知识产物 | 文档经验、Python skill、lesson、grounded plan各自有表示 | 共享产物引用/版本/来源/适用范围，内容仍按协议区分；不要把所有内容强制转成同一种memory文本 | 同一发布/冻结流程处理两协议；读错协议明确报错 |
| 当前计划与长期知识 | 计划会包含临时子目标和运行状态 | 不默认跨任务继承计划；只有显式提炼的经验/skill可发布 | 新任务清空计划；冻结快照不含Python变量和仿真状态 |
| 两套cells历史/执行机制 | HexaShell与PyRUA工具和图像策略不同，部分会话能力重复 | 先统一execute/feedback/close和预算合同；保留各自原语与上下文策略，不仅按名字合并类 | 相同跨轮变量/异常/取消用例跑两实现，差异逐项解释 |
| 循环中的机制与策略 | `RobotCellsWorkflow`仍有deadline检查与协议解析 | deadline查询归runtime上下文；provider解析与工具参数校验归适配/组件；methods只决定继续/结束 | 替换时钟/transport不改方法；非法消息零动作，预算由同一计数器约束 |
| Campaign可组合性 | 内置仅Agent/Exploration；PyRUA/HexaShell/ICL/窗口监督未全部有Trial适配 | 补显式TrialExecutor，不用万能shell命令掩盖方法返回协议；不要复制四套批处理 | 各执行器同一cancel/result/record合同，错误返回不能伪装success=false |
| 结果类型 | Trial成功是布尔值，异常虽保留但统一分类不足 | 增加任务结果与执行有效性两个维度；分析层决定统计分母 | 原生失败、模型输出错误、环境崩溃三fixture在报表可分辨 |
| Playground reset | 当前Evo reset不可用，新Trial不能替代同会话reset | 独立“会话—场景重置—记录分段”合同，分别保留代码状态和各类预算 | reset保留x与调用预算，更新原生控制段；两段LeRobot不粘成假连续轨迹 |
| 训练/开发/测试隔离 | Campaign固定列表和hash有，封存场景计划/配对对照未齐 | 场景分配属于methods；只读发布、清单和恢复ledger属于runtime；统计属于analysis | 冻结前无法读取Test计划；Test2看不到Test1工作区；恢复不重复完成项 |
| 原语跨benchmark | 相机/机械臂几何部分与算法耦合 | 几何/限位/相机配置经robot/benchmark合同注入；动作算法保持可独立测试 | 同一算法夹具换双臂/单臂adapter；无需导入另一个benchmark源码 |

不建议为了八个名字再建八套顶层框架。需要优先增强的是**计划、验证证据、候选评分、知识产物、Trial/场景生命周期**这几类共享契约；各方法保留不同的组合规则。

## 复杂能力的最小组合验证

下列是组合用例，不重复计算为原子功能。涉及随机性的真实任务不能保证在给定短预算内自然失败；可以在C级注入固定响应覆盖分支，但必须标记为夹具，E级记录不得伪装自然失败或成功。

| 单元 | 覆盖ID | 最小过程与预算单位 | 必须留下的证据 | 只证明什么 / 不能证明什么 |
| --- | --- | --- | --- | --- |
| M01 关键交互取样 | I06–I09、C16–C17 | 合成0–70步的7个十步交互；不启动仿真 | full与anchor逐条选取、GAP区间、原始存储哈希 | 证明选择语义；不证明少token更成功 |
| M02 三种动作接口 | I11–I14、B01–B09 | 同初始姿态分别关节目标/末端规划/末端增量，各一次可达与不可达请求 | 请求、编译轨迹、真实回执、失败时零步或前缀 | 证明接口区别与执行；不是规划质量排名 |
| M03 监督闭环 | S01–S11、S16 | C级用风险7/8触发；E级选一个可观察偏差，完成判定→短修复→交回→复核即可 | 原报警帧与专家新帧、真实修复步、policy reset、复核schema | 证明监督链可运行；单例不证明检测准确率 |
| M04 VLA子任务交回 | R04–R06、C09 | 真实Pi0.5一个或少数chunk，达到抓取判据就交回 | 真实输入/权重、逐步抓取判据、丢弃后缀 | 证明策略接通及停止机制；启发式不是抓稳真值 |
| M05 经验迭代 | R11–R18 | 2次短尝试：失败经验→发布→第二次读取；fixture可精确保证分支 | 两个cell、草稿、合并报告、第二轮真实输入、原生评分 | 证明跨轮信息流；成功不能单独归因于记忆 |
| M06 无模型配方复用 | R19–R21、P16 | 1次产物生成+1次新状态执行；验证不同对象位置 | 产物版本、当前定位、相对偏移、LLM调用为0 | 证明冻结执行；RPent相对配方与PyRUA固定程序需分别执行 |
| M07 两种代码harness | H01–H02、P02–P04 | 每实现2–3个cell：定义helper→含短循环→错误修复 | 模型轮数、真实工具调用数、变量保留、异常后缀停止 | 证明代码循环/记录；不证明自进化 |
| M08 EMERGE计划恢复 | E01–E05、E11–E14 | 2个主线目标+1个恢复分支；注入一个迟到旧版本验证 | 每次plan revision、pointer、retry、验证对应action | 证明状态转换/迟到结果隔离；缺项不能由普通栈测试替代 |
| M09 世界模型候选选择 | E16–E20 | 真实世界模型请求K=2；真实评分器两候选；只执行选中chunk短前缀 | 任务/阶段文本、候选seed、未来帧、评分来源、选中动作 | 证明服务与闭环；不证明best-of-N提升成功率 |
| M10 原版Playground→Test | V01–V18 | 1个固定Playground，至少reset一次；冻结；之后采样2个Test场景 | reset前后变量/预算、冻结时刻、场景清单、全新Test工作区 | 最少3个场景会话，其中Playground有多个控制段；不是跨任务泛化证明 |
| M11 学习效果配对 | V19、R22、C27 | 同一冻结版本、同一组两个Test场景分别带/不带知识，共4个测试回合；再扩seed | 输入差异只限知识、双组原生分数、耗时/token、失败分类 | 4个回合只检验对照执行机制；统计显著性需更多配对样本 |
| M12 离线程序/工具进化 | P17、H28、C19 | v0开发失败→生成v1→开发集选择→冻结→未见场景测v1；另保留较差候选 | 候选父子关系、实际失败反馈、选择理由、测试不回流 | 缺官方优化器时只能验自有扩展，不能标官方复现 |
| M13 中断恢复 | V21、C11/C22 | 两Test完成一个后终止宿主，再按封存计划恢复 | 已完成项不重跑、原失败证据保留、相同seed与知识hash | 证明恢复语义；不是允许自动挑成功重跑 |
| M14 训练数据边界 | C23–C25、H21 | 1次真实LLM失败回答、1次无模型调用的动作拒绝、3个真实控制步 | 对话样本数、原始诊断、3步动作与每相机视频对应关系 | 证明导出忠实；不证明数据能提高训练效果 |

最省资源的安排：先把U/C级在CPU夹具中跑完；S级按**实际使用的不同模型/端点**分别真调用；E级复用上述短场景片段；最后再做M10–M13跨回合验证。不能预先承诺“固定两条轨迹验收全部八个方案”，因为知识冻结、重置、模型服务与独立Test有不可省略的生命周期边界。

## 哪些缺项真的是缺参考

| 项目 | 公开状态 | OpenRSI当前缺口 | 正确处理 |
| --- | --- | --- | --- |
| HexaShell旧版TaskTools进化优化器 | 固定版本README明确不含evolution loop | H28缺少原版候选生成/修订/选择驱动 | 可支持外置冻结工具评测；独立实现优化器须标新方法，不能拿数万行成品当生成过程 |
| PyRUA-RSI程序生成管线 | 有54个固定程序与评测端点；已查版本未定位完整生成/选择驱动 | P17；P16评测入口则有参考但尚未接 | 先接可确定的冻结程序执行；向上游定位/确认生成器前不声称完整离线RSI |
| PyRUA-Coder训练配方 | 有模型说明/推理用法；已查版本未定位完整GRPO训练流程 | P20，属于参数训练，不是P17的程序优化 | 依据论文v2 §5/附录J核对二元任务reward、组内采样与全参数GRPO；训练代码待定位不等于论文缺算法说明 |
| HexaShell新版skill学习流程 | README描述分析agent草稿+人工审核；未定位完整独立学习驱动，开发记录不随发布 | H27尚未做自动串联与审核产物管理 | 可以复现公开的人工参与流程；不能假设是无需人工的递归优化器 |
| EMERGE计划/专家/视觉中断/记忆合并/WAM best-of-N | 有具体公开代码 | E01–E23多项未完整迁入 | 应列“有参考待迁移/待真服务验收”，不是缺源；优先复用现有候选组件 |
| EmbodiedEvo reset、冻结后场景采样、独立Test与恢复 | 有公开代码和协议，但该固定版本无项目级许可 | V05/V06/V12/V21等缺项 | 区分复制授权与机制实现；当前自有实现可补协议，不能声称不存在参考 |
| 自动跨任务探索、EMERGE多步想象树 | 本次固定版本并非明确的必需机制 | V23/E25是扩展 | 先写算法定义、输入权限和对照条件，再实现；不计入原版必需覆盖率 |

## 验收记录与实施顺序

每个功能ID保留三项独立结论：**行为通过、架构边界通过、参考语义一致**。可另标S/E/X/A证据等级。一个“已接”勾选不能同时替代三项结论。

每次执行应记录：功能ID/组合单元ID、代码版本、配置哈希、benchmark与场景、模型/权重版本、实际请求与回执路径、断言结果、失败类别。沿用现有runs/对话/机器人记录，验收报告只引用证据，不复制第二套transcript或视频。

| 顺序 | 重点 | 验收出口 |
| --- | --- | --- |
| P0 | C类合同、E01–E05计划语义、V05/V06 reset与分段、V12封存场景、C21执行器边界 | 能明确判断运行/失败/未开始；状态与知识不会串场景 |
| P1 | 把已有八方法的U/C级断言落实；逐个接通真模型；复用候选结构接E16–E20 | 每个方法有小而真实的闭环证据，非仅配置或替身通过 |
| P2 | M10–M13跨场景、只读迁移、恢复与对照；完善post-rollout知识提炼 | 不依赖人工改路径即可跑公开协议，测试数据不回流 |
| P3 | 缺源生成器定位；获准或独立实现后明确方法标签；多seed效果实验 | 区分原方法复现、接口替代与OpenRSI新算法 |

优先补行为契约及断言，再按断言暴露的依赖问题移动代码；不要为了目录对称一次性搬完所有文件。当前工作的下一步应由这张表选ID推进，而不是再以“某方法跑通一条任务”作为整套方法完成的替代指标。


## 参考版本与公开性

检查日期：2026-11-05。结论限定于以下固定版本；上游后来新增代码时应重新核对。“未定位”不是对所有分支、论文补充材料或未来版本的绝对断言。外部源码只用于阅读与核对，本次未复制其实现或运行其方法。

| 方案 | 固定参考 | 本次重点核对 |
| --- | --- | --- |
| RoboICL | [17b379a](https://github.com/Mosi-AI/RoboICL/tree/17b379a6deea33f71bd31e05bd60d1daf627acfb) | 交互语法、示范、anchor、Cartesian闭环；本地同版本源码 |
| Spotter | [e90090c](https://github.com/zqc3117/Spotter/tree/e90090cbbd625d27f140b771cf72dfe0110b4a9d) | 已迁入分支范围及原项目监督条件；对照[迁入来源](../licenses/integration-sources.json) |
| RPent | [0e406bb](https://github.com/RLinf/RPent/tree/0e406bb96d670d0c18a4cea9a6ea047119661d19) | [memory manager](https://github.com/RLinf/RPent/blob/0e406bb96d670d0c18a4cea9a6ea047119661d19/rpent/memory/manager.py)、各机器人能力边界、[本地指纹与验收](../openrsi/config/references/rpent.json) |
| RoboProbe | [3c0bc68](https://github.com/RoboProbe/RoboProbe/tree/3c0bc68383a75bf3fa2d7bfc5ab1d1241c7e171e) | 关节/末端接口、原生规划、示范/图像窗口；对照[迁入说明](roboprobe-integration.md) |
| HexaShell 新版 | [e0190dd](https://github.com/HexaFuture/HexaShell/tree/e0190ddb757955131578e9f9071f4ee8e7113f7a) | 通用14工具、cells、图像窗口；[README](https://github.com/HexaFuture/HexaShell/blob/e0190ddb757955131578e9f9071f4ee8e7113f7a/README.md)说明skill草稿来自记录分析并经人工审核；完整目录中未定位独立skill学习驱动 |
| HexaShell 旧版 TaskTools | [d1a2a24](https://github.com/HexaFuture/HexaShell/tree/d1a2a24dc4c528a652b359fd689398530ef941d8) | [README](https://github.com/HexaFuture/HexaShell/blob/d1a2a24dc4c528a652b359fd689398530ef941d8/README.md)明确不含harness/evolution loop，仅有冻结工具等产物 |
| PyRUA-Lean | [a8ed9fa](https://github.com/DAGroup-PKU/PyRUA-Lean/tree/a8ed9fab9084c971d684136faf6d21e1afabd5b0) | [离线程序说明](https://github.com/DAGroup-PKU/PyRUA-Lean/blob/a8ed9fab9084c971d684136faf6d21e1afabd5b0/integrations/xpolicylab/PyRUA_RSI/README.md)、[Coder说明](https://github.com/DAGroup-PKU/PyRUA-Lean/blob/a8ed9fab9084c971d684136faf6d21e1afabd5b0/docs/models/coder.md)；检查src/docs/integrations中的生成与训练入口 |
| EMERGE | [d6d0a2e](https://github.com/EMERGE-Policy/EMERGE-Policy/tree/d6d0a2e2016ce363be8a9c5352c849a161291aef) | [update_plan](https://github.com/EMERGE-Policy/EMERGE-Policy/blob/d6d0a2e2016ce363be8a9c5352c849a161291aef/Emerge/agent/tools/update_plan.py)、[visual_monitor](https://github.com/EMERGE-Policy/EMERGE-Policy/blob/d6d0a2e2016ce363be8a9c5352c849a161291aef/Emerge/agent/visual_monitor.py)、[WAM planner](https://github.com/EMERGE-Policy/EMERGE-Policy/blob/d6d0a2e2016ce363be8a9c5352c849a161291aef/robot/wam/planner.py)、[memory](https://github.com/EMERGE-Policy/EMERGE-Policy/blob/d6d0a2e2016ce363be8a9c5352c849a161291aef/Emerge/agent/memory.py) |
| EmbodiedEvo | [689a09b](https://github.com/Einsia/EmbodiedEvo/tree/689a09b419d2555bf94f7345f58c62969a43739e) | [PROTOCOL](https://github.com/Einsia/EmbodiedEvo/blob/689a09b419d2555bf94f7345f58c62969a43739e/docs/PROTOCOL.md)、[session_runner](https://github.com/Einsia/EmbodiedEvo/blob/689a09b419d2555bf94f7345f58c62969a43739e/orchestrator/session_runner.py)、[许可声明](https://github.com/Einsia/EmbodiedEvo/blob/689a09b419d2555bf94f7345f58c62969a43739e/README.md#license-and-third-party-material) |

不要把“源码可见但授权未明确”“有代码尚未迁入”“只有发布产物”“没有跑指定模型”混成“没有开源”。EMERGE 已记录的许可证文本/元数据冲突、EmbodiedEvo 的许可状态见[来源记录](../licenses/native-methods-integration.json)；这些是固定版本事实，不推断额外授权。
