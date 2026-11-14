# OpenRSI 全盘架构审查

> 历史审查记录，描述当时版本。当前架构见 [代码架构](../../openrsi/README.md)，当前支持边界见 [功能支持](../capabilities.md)。

审查日期：2026-11-05。分支：`xzx/user/openrsi_v0.3`。基线 HEAD：`01c93cd31a965dbeb3ff99366302a1435dbc32d8`，**包含当前未提交的代码变更**。本次只新增审查材料，没有移动、删除或修改运行代码。

> 本报告保留审查时的代码快照与问题描述。之后的实施、接口迁移及未完成事项见 [架构调整记录](architecture-adjustment-20261105.md)。报告中的旧源码路径是审查时位置。

## 结论

现有 `components → methods → runtime → integrations` 的职责区分值得保留；这里表示协作关系，不是 Python 导入方向。主要问题是：**不同方法接入后，若干文件仍保留了各自完整的小型执行框架，公共层还没有完全收拢。**

不建议再增加一套顶层 `experiments/skills/harness`。优先调整现有模块内部：

1. 底层：将机器人专用参数、纯算法、工具包装和执行机制分开，消除真实重复与反向依赖。
2. 中层：配置只描述和校验；方法只决定调用顺序；Runtime 统一执行权、预算、取消、记录与装配。
3. 顶层：内层执行与外层研究流程共用明确的能力、结果和知识快照契约，保留不同方法的算法差异。

“更通用”应体现为新增方法时不再复制服务、预算、记录代码，而不是把所有功能塞进一个更大的基类。

## 范围、证据与限制

| 范围 | 本次覆盖 |
| --- | --- |
| 自有文件 | 994 个：Git 跟踪的现存文件，加未忽略的新文件 |
| Python 定义 | 681 个 Python 文件，5,587 个类、函数、方法及嵌套定义 |
| `openrsi/` | 790 个文件，其中 579 个 Python 文件、90,895 行 Python 文本；行数包含注释和空行 |
| 非 Python 文件 | 配置、提示、Shell、环境脚本、文档、许可、构建声明纳入清单；二进制附件登记用途和大小 |
| 外部依赖 | 检查 4 个 Git 子模块指针、下载/安装清单与调用边界；不逐函数审查第三方仓库内部 |
| 本地生成目录 | 检查 `data/runs/build/.venv/.venvs/.tools/egg-info/__pycache__` 的用途与版本管理边界，不遍历模型张量和历史轨迹内容 |
| 验证 | 本轮 43 项针对性测试通过，1 个第三方 pytest 插件弃用警告；没有调用模型或运行仿真轨迹 |

全文件 AST、导入和定义清点是完整的；人工深入阅读集中于入口、核心调用链、跨层边界、大文件、重复实现和既有失败反例。**这不是对 5,587 个定义逐个执行后的功能正确性证明**，也不是八篇论文的完整复现验收。单独的论文验收要求见 [论文功能验收表](../rsi-paper-acceptance.md)。

本地证据：

- [逐文件职责与建议清单](../../runs/architecture-review/20261105/files.csv)：路径、规模、定义入口、静态调用方、职责、建议、问题编号、SHA256。
- [全部 Python 定义索引](../../runs/architecture-review/20261105/definitions.csv)：类/函数/方法/嵌套定义及行号；其中的模块归类不等于逐函数动态验收。
- [依赖边](../../runs/architecture-review/20261105/dependencies.csv)、[循环与重复函数](../../runs/architecture-review/20261105/dependency-findings.txt)、[测试输出](../../runs/architecture-review/20261105/tests.log)、[版本快照](../../runs/architecture-review/20261105/snapshot.json)。

上述 CSV 和日志位于 Git 忽略的 `runs/`，供本地复查，不作为框架代码或内置实验资源发布。计数为生成本报告前的快照，不包含本报告自身。

## 优先调整项

P1 表示优先影响功能组合、验收或数据完整性；P2 表示职责与维护成本问题；P3 表示目录和命名整理。它们是本次重构顺序，不是漏洞等级。

| 编号 | 优先级 | 已确认的问题 | 调整目标 |
| --- | --- | --- | --- |
| A01 | P2 | `core` 包含 RoboDojo 14 维通道、具体 ActionSpec 和大量模型可读结果文案 | 公共契约与机器人布局、工具呈现分开 |
| A02 | P1 | 感知反向依赖工具私有函数；通用计算混合 X5/相机默认值 | 感知/动作只依赖数据和明确的机器人描述 |
| A03 | P1 | `components/tools` 含代码运行、watchdog、隔离和大段感知/运动实现 | Tools 负责能力接口，Runtime 负责执行，算法归各组件 |
| A04 | P1 | 方法层、ICL Runtime 和监督 Shell 各自混合流程与执行机制 | 流程在 methods，执行机制在 runtime，模型格式在 providers/context |
| A05 | P1 | 环境宿主与评测重复实现原生环境/状态/转换；存在完整相同函数 | 集中原生适配，提取共用评测机制，保留采样策略差异 |
| A06 | P2 | config 构造算法对象，配置与组件形成双向层级依赖 | 配置纯数据化，装配移到 Runtime |
| A07 | P1 | 通用知识绑定仍依赖 `embodied_evo` 配置；异常 trial 没有独立结果 | 独立知识快照接口、通用 trial 状态和 executor |
| A08 | P1 | 多条平行运行链、Shell 批处理和 Campaign 尚未统一连接 | 共用执行上下文中的基础能力，不强行统一所有流程 API |
| A09 | P2 | 记录写入、媒体、训练导出形成静态依赖环，关闭时承担导出调度 | 独立记录存储与终结/导出服务 |
| A10 | P1 | 机器人传感器/控制元数据不完整，频率靠探测属性 | 显式声明相机、状态、动作、坐标、频率与时间信息 |
| A11 | P1 | 各运行链预算/取消不一致；通用服务关闭没有总期限；本地模型预检不一致 | 共用生命周期契约和启动前检查 |
| A12 | P3 | 历史兼容、现行维护工具与缓存残影混在一起 | 区分后退出旧路径，避免删除仍承载独有功能的实现 |
| A13 | P2 | 多种工具描述/模型接口并存，日志类别还依赖操作名称推断 | 统一能力元信息与调用信封，保留原生 API 差异 |
| A14 | P2 | 源码目录假设、安装兼容例外、来源与依赖清单需集中说明 | 保持轻量、显式资产来源与环境边界 |
| A15 | P2 | 架构测试主要检查顶层绝对导入，不能发现职责错位和相对导入越界 | 补子域边界与实际端口验收 |
| A16 | P3 | 多个 JSON/数组/图像辅助实现，部分语义不同 | 相同语义合并，不按函数名机械替换 |

## 底层：具体函数应该放在哪里

### A01：Core 中仍有具体机器人的实现

[core/motion.py](../../openrsi/core/motion.py) 的 `JOINT_CHANNELS` 固定为左右臂各 6 关节加 1 夹爪；`RoboDojoActionSpec.__post_init__()` 用这套通道宽度校验。`ActionSpace.decode()` 直接产生这套 joint 字段。它们已被动作和 Agent 组件使用，因此不能直接整体挪到 integrations，否则会制造组件对适配层的反向依赖。

建议保留通用 `ActionSpec/ActionLayout` 契约，将通道作为构造参数；由 RoboDojo 适配器和 robot profile 提供 14 维布局。`MotionPlan/MotionOutcome` 可以继续保留；它们携带推理与编译反馈，不应仅因和 `ActionChunk` 都含动作就强行合成一个类型。

[core/robot_results.py](../../openrsi/core/robot_results.py) 的 `Move/Grip/Thing/Status` 等返回结构有共享价值，但约 512 行中包含大量 `__repr__` 文案与格式化。数据类型留在公共契约；面向模型的文本呈现逐步移到 `components/tools` 的 formatter。不得因移动文案改变模型实际看到的信息。

### A02：感知与 Tools 存在真实的反向依赖

具体依赖：

```text
tools/python_cells/primitives.py:39 → perception/rgb_geometry.py
perception/rgb_geometry.py:298 → tools/python_cells/primitives.py
robot_pixels() → tools._opening(state, arm)
```

这里不是命名问题：底层像素遮罩为了读取夹爪开合，反向依赖整个工具集合。应将状态解码放在 `perception/robot_state` 或机器人状态适配器中，由两边共用，感知不再调用工具私有函数。

`pose_control/driver.py`、`rig.py` 和 `perception/multiview` 引用 `config/robots/robodojo_x5.py`；部分算法直接采用固定臂名、默认相机和桌面参数。数学/几何算法应继续属于 components，机器人模型、相机标定、夹爪语义由明确的 profile 注入。**X5 专用运动学本身并非错误位置**，需要避免的是把它当成任意 benchmark 均支持的默认通用能力。

当前 `shell_motion`、`pose_control`、`x5_kinematics`、Cartesian 编译不是相同算法：路径插值、姿态定义、控制限制、失败反馈都可能不同。先共享状态/几何/类型与配置，不合并其全部控制逻辑。

### A03：Tools 既是接口，又承担了算法和执行宿主

| 文件/函数 | 当前内容 | 建议位置 |
| --- | --- | --- |
| `tools/python_cells/primitives.py::move_pose/grip/home` | IK、路径、控制反馈 | `components/actions`，工具层只包装参数和结果 |
| 同文件 `world_points/object_geometry/probe/locate` | 点云、投影、物体测量 | `components/perception`；native 字段转换由 adapter 提供 |
| `tools/python_cells/program.py::load_policy/run_policy` | 修改导入路径、执行生成程序、线程计时器、异常结束 | `runtime` 的 code execution 子域 |
| `tools/python_cells/sandbox.py` | AST 校验、builtins 与文件权限约束 | 纯代码校验可独立复用；执行防护由 Runtime 持有 |
| `tools/python_cells/cells.py::ArmToolkit` | 工具描述、程序执行、交互预算、历史图片 | 工具描述保留；执行会话/预算迁到 Runtime |
| `tools/shell_registry.py::Registry` | 外部工具包动态加载、说明拼装、dispatch | 声明/验证留 tools；加载和运行资源由 Runtime 管理 |

`CapabilityRegistry` 与模型可见工具应继续存在。用户定义一个感知函数不应同时接管 Python 进程、超时和实验目录。这里的收敛也不能把现有隔离降级为任意主进程 `exec`。

### A05：环境和评测中的重复已经可以精确定位

静态比较忽略函数名和行号、保留函数体，对长度至少 10 行的函数发现 **17 组 AST 相同实现**。例如：

| 函数 | 重复位置 | 建议 |
| --- | --- | --- |
| `_clone_state_value`、`_controller_objects` | `integrations/benchmarks/state/robocasa.py` 与 `runtime/evaluation/branching.py` | 共用 benchmark state 适配 |
| `create_robocasa_env` | `evaluation/robocasa.py:183`、`robocasa_tracked.py:188`、`targeted.py:212` | 保留评测参数，统一原生环境工厂 |
| `_grasped_object_names` | `observations/robocasa.py:52`、`robocasa_tracked.py:253`、`targeted.py:277` | 共用观测/评分适配；保持 privileged 边界 |
| `_validate_single_response` | 三个 RoboCasa evaluator | 共用策略响应校验 |
| `_save_episode_videos`、部分 `run_evaluation` | 三个 RoboCasa evaluator | 共用视频/批次机制，注入不同 episode 策略 |

不能因此删除 `tracked/targeted/branching` 这些能力。追踪未来状态、从失败快照做分支、定向采样的流程差异需要保留。

两个宿主也需要拆职责：

- [runtime/hosts/robocasa.py](../../openrsi/runtime/hosts/robocasa.py)，2,564 行：`RecoveryEnvService` 同时处理环境构造、原生状态、恢复、policy、harness advance、报告。
- [runtime/hosts/robotwin.py](../../openrsi/runtime/hosts/robotwin.py)，1,820 行：包含 `_PolicyClient`、图像写入、GPU 配置、seed cache、原生 observation、RPC 和 episode 控制。
- [runtime/evaluation/branching.py](../../openrsi/evaluation/runners/branching.py)，2,888 行：还包含 `VisualVerifierClient` HTTP 请求、快照、采样调度、视频和结果输出。

原生环境构造/状态/动作转换进入 integrations；模型请求进入 providers/transport；分支选择规则进入 methods；预算、调度、资源与记录留 runtime。优先合并已确认相同的实现，再迁移其他逻辑，避免一次性改写仿真行为。

### A10：机器人数据格式应由环境契约保证

[integrations/benchmarks/recording.py](../../openrsi/integrations/benchmarks/recording.py) 的 `control_frequency()` 依次猜测 `additional_info.frequency`、`control_freq/control_frequency/frequency`。`core.Environment` 和 `Observation` 没有要求明确的频率或统一传感器描述。

当前 LIBERO-PRO 包装器没有暴露这里需要的频率；已有真实验收暴露 LeRobot/视频导出缺口，本轮 `test_c25_current_limit_libero_wrapper_has_no_frequency_contract` 再次确认该限制。标准 LIBERO 和 LIBERO-PRO 是不同适配器，不能把标准 LIBERO 的修复视为两者均完成。

建议增加小型 `SensorSpec/ControlSpec` 契约，描述 camera ID、顺序/布局、RGB 编码、state/action 字段、单位、坐标系、控制周期，以及实际时间戳。由 benchmark/robot adapter 提供；模型 view 可以独立裁剪，UI 拼图和 LeRobot 从同一份原始元数据生成。不要靠方法名判断视频布局，也不要为导出成功猜一个 FPS。

## 中层：模块边界与命名

### A04：流程算法与执行机制尚未完全分开

明确的反例是 [methods/workflows/code_dialogue.py](../../openrsi/orchestration/workflows/code_dialogue.py)：

- `_resize_png/image_part/openai_tools` 编码图片和 provider 工具格式。
- `_execute_with_deadline()` 创建计时器并直接调用 `ArmToolkit.execute_tool()`。
- `run_openai_agent()` 同时处理对话循环、重试、usage、工具执行、预算和停止。
- 模块级默认值直接读取 `PYRUALEAN_*` 环境变量；文档还描述旧 `messages.json/openai_events.jsonl`，与实际统一记录路径不完全一致。

注入 `transport` 是进步，但没有消除混合职责。方法应表达“何时询问、何时运行代码、如何反馈、何时结束”；Provider 管 wire 编码和传输，Runtime 管 deadline、调用和记账。

[runtime/icl/policy.py](../../openrsi/methods/robo_icl/policy.py) 的 1,291 行 `ICLAgent` 也混合消息构建、记忆选择、请求预算、恢复请求和动作解析。已有通用 memory/context/actions 应继续复用，把剩余决策策略迁到组件/方法，不需要新增 `roboicl` 专属实现包。

[runtime/supervision/driver.sh](../../openrsi/orchestration/supervision/driver.sh) 有 2,586 行，实际承担成对实验、筛查/判断/干预、异步窗口、知识提炼和结果聚合。它是**仍在使用的完整流程**，不是删掉就能消除的兼容包装。先逐项将其能力映射到 Python 方法与 Campaign，完成等价验收后才退休旧路径。

### A06：配置加载器不应创建组件

[config/pipeline.py](../../openrsi/config/pipeline.py) 标注为 dependency-free，却导入 context/detection/intervention/memory，并实现 `build_context/build_memory/build_monitor/build_intervention`。`config/planning.py` 为校验 `max_depth` 实例化 `PlanStack`。其他配置也导入组件甚至 benchmark 适配器。

层级上存在 `components → config` 和 `config → components` 两个方向；**这不等于发现了 Python 导入即失败的模块循环**，但让配置层无法作为纯数据入口使用。

建议：

- `config` 保留加载、字段校验、默认值和声明；组件特有参数契约可由组件导出纯 schema，避免复制验证逻辑。
- 构建实例集中到 `runtime/assembly`，按能力注册工厂；Config 不调用算法构造器。
- 现有 YAML/JSON 不必为了统一扩展名全部转换；优先统一字段意义和装配链。
- `native_methods.py` 语义不明确，可拆成通用能力设置与明确的 method preset；`config/experiments`、`launch`、`profiles` 应分别用于实验方案、进程部署和可组合配置块，不能都成为任意参数容器。

### A07：Knowledge、Plan 和 Method preset 尚有耦合

[runtime/campaign_knowledge.py](../../openrsi/memory/knowledge/publication.py) 明确要求：`skills_lessons` 必须为 `agent` executor 且含 `embodied_evo` 配置，随后改写 `phase/publication`。所以 `WorkspaceKnowledge` 类虽然已通用化，外层装配仍不能直接把同一知识系统交给其他方法。

[runtime/agent_run.py](../../openrsi/orchestration/assembly/agent.py) 在 verification 路径检查 `isinstance(workflow, VerifiedAgentWorkflow)`；[config/native_methods.py](../../openrsi/config/agent.py) 强制特定方法名与配置块配对。这会限制用户用新 workflow 组合现有验证和持久代码能力。

建议增加的是**共享协议**，不是第三套知识存储：

```text
KnowledgeProvider: open(access) → snapshot() → freeze() → verify(snapshot)
Snapshot metadata: protocol/version/digest/source trials/access
```

`ExperienceCorpus` 和 `WorkspaceKnowledge` 各自实现协议，保留不同内容格式。Method preset 选择协议与能力，Campaign 只管理生命周期和跨 trial 绑定。

记忆进一步区分：

| 内容 | 当前承载 | 判断 |
| --- | --- | --- |
| 不可变交互经历与选择视图 | `MemoryUnit/MemoryStore`、memory_in/out、protocols | 方向合理，保留 |
| 对话/工具/trajectory facade | `conversation.py/tool_memory.py/episode.py/trajectory.py` | 输入协议不同，不应按文件多就删除；继续共用底层 store |
| 提炼经验、Skills/Lessons | `ExperienceCorpus/MemoryBank/WorkspaceKnowledge` | 独立知识内容，统一快照生命周期，不强塞成执行步 MemoryUnit |
| 当前任务/恢复计划栈 | `memory/plan_stack.py` | 是活动规划状态，建议移到 `components/planning/state.py`；持久化由 Runtime 注入 |

论文方法名可以保留在 presets、来源文件和文档中。`EmergeWorkflow/EmbodiedEvoWorkflow` 作为参考流程入口是合理的；通用验证、知识和执行类不应依赖这些名字。

### A08/A11：共用执行机制，而不是统一成一个巨型 Runner

现有链路至少包括 Agent、Episode、window supervision、ICL、native policy、robot cells、shell 和 motion planning。它们有不同 `context_kind` 是合理的：同步 action chunk 与异步代码程序不需要拥有完全相同的方法。

问题在于它们不共享足够明确的基础能力：

- Agent 决策/工具预算、ICL 请求预算、code cell deadline、Shell deadline 分散实现。
- [runtime/services/core.py](../../openrsi/runtime/services/core.py) 的 `close()` 等待所有 active calls 结束，没有统一取消和总关闭期限；不能据此假设所有服务都能及时停止。
- 通用 `LocalPolicyAdapter` 在宿主预检缺失权重前即可尝试启动子进程；已有 `local_pi05` 路径会提前拒绝，行为不一致。
- Campaign 内置 executor 只有 `agent/exploration`；虽然已有插件点，但其他运行链不会因为有 registry 就自动支持外层研究循环。

建议在现有 core/runtime 中收敛 `RunContext/Budget/CancelToken/Outcome` 的最小协议：一次实验身份、控制步/调用/时间预算、单写者执行权、取消、原生评分、记录 sink。各流程保留自己的 context 扩展。方法注册、服务注册和 trial executor 是不同注册域，应分别保留。

[runtime/campaign.py](../../openrsi/orchestration/campaign/runner.py) 的 `trial()` 只有成功返回后才追加 `TrialResult`；异常时只保存父 Campaign error。应让每次实际启动的 trial 都有 `completed/error/interrupted/unscored` 等状态，`success` 允许未知，保留已经执行的证据。未知不应强制算成任务失败，也不应直接从运行账本消失。

### A09：记录层应有独立的终结流程

已发现的静态依赖环包含：

```text
runtime.recording
  → media / datasets.recording
  → datasets.eligibility / llamafactory / collection
  → runtime.recording.atomic_json
```

这些多数采用函数内导入，**目前不意味着启动报循环导入错误**。问题是 `ExperimentRecorder.close()` 同时管理日志、临时文件、媒体生成、训练导出和导出错误状态，修改训练格式会影响记录生命周期。

建议分为写入器、共享 reader、finalization/export 三部分；都可放在现有 runtime/analysis 子域。将 `atomic_json` 等纯 IO 下沉，在显式终结服务中安排媒体和数据集导出。保留用户当前需要的“运行 JSON + 多模态引用”和独立聚合训练集，不增加一份为 UI 单独保存的重复对话。

`ArtifactStore` 的 `array_artifact` 与实验 recorder 的附件引用也是两套格式，前者仍用于工作目录和 experience 产品。先区分工作产物与公开记录；可统一引用解析与完整性语义，不能直接删掉其中一套导致知识产品丢附件。

### A13/A16：接口统一的粒度

- Chat/Responses/native coding session 的 wire 格式和会话语义不同，保留对应 provider adapter。`chat/structured_chat/judge/tool_client/cell_gateway` 可以按普通生成、结构化生成、工具会话归组，并共享调用元信息、错误分类、usage 与记录回调；不把它们全部合成一个 `generate(dict)` 大开关。
- `CapabilityRegistry`、`TOOLS`、shell schema 和 Python facade 需要共用能力元信息：副作用、参数、返回、所需机器人/服务能力。具体协议渲染仍独立。
- `ServiceRuntime.invoke()` 根据操作集合推断 LLM/policy/benchmark 类别，甚至有 `icl_rpc` 名称特判。建议在 adapter operation 描述中明确类别和副作用；执行角色与连接类型继续解耦。
- `runtime.recording.atomic_json` 与 `utils/io/json.atomic_write_json` 都原子替换，但父目录创建、fsync、Unicode 和输入限制不同。先明确共同 IO 合约再合并，不能直接替换后改变持久性。

## 全目录职责判定

逐文件建议见 CSV；下面覆盖各目录的主要定位与调整边界。

| 目录 | 保留的职责 | 调整 |
| --- | --- | --- |
| `components/agent` | 模型/规则输入到决策 | 拆出 motion planning 中的动作编译、配置解释和展示细节 |
| `components/actions` | 动作变换、规划、IK、执行结果判断 | 注入 robot spec；不同动作算法不机械合并 |
| `components/perception`、`multiview` | 感知算法、几何计算、场景测量 | 移除对工具私有函数的依赖，分离固定机器人参数 |
| `components/context` | 提示、证据、已选记忆的组合 | 与 memory selection 和 provider wire 编码区分 |
| `components/detection` | 检测输出、风险和状态判定 | 不和 intervention 合并；触发频率/升级时序属于 methods |
| `components/intervention` | 修复建议、计划与规则 | benchmark 专属修复策略可保留并显式命名；原生执行另放 |
| `components/memory/definition` | MemoryUnit、视图与协议声明 | 保留，不扩成所有运行状态的仓库 |
| `components/memory/memory_in` | 交互摄取、经验提炼、示例读取 | 保留；来源格式适配可独立 |
| `components/memory/memory_out` | 检索、采样、压缩、视图选择 | 保留，选择与原始存储分离 |
| `components/memory/management` | 存储、索引、发布、冲突与快照 | interaction store 与知识 corpus 分域 |
| `components/memory/protocols` | 内部单元与外部内容协议 | 保留，benchmark 原生字段转换不放这里 |
| `components/tools` | 能力声明、参数验证、工具包装 | 移出运行宿主和大块算法 |
| `methods/workflows` | 内外层时序、分支、终止与升级 | 去除执行机制；参考方法可作为轻量 preset |
| `methods/registry.py`、`policies.py` | 方法发现、流程规则 | 保留；明确 context capability 要求 |
| `core` | 跨层类型、端口、错误、记录契约 | 移出固定 embodiment 与长格式文案；补最小元数据契约 |
| `runtime` 根目录 | 实验装配、执行、记录协调 | 按 assembly/execution/recording 等现有职责归组，减少平铺 |
| `runtime/services` | 角色路由、会话、执行权、生命周期 | 保留，与 integrations 的连接实现不合并 |
| `runtime/hosts` | 仿真进程与主线程宿主 | 原生环境细节归 integrations，服务宿主只负责运行 |
| `runtime/icl`、`motion_planning` | 对应执行上下文 | 算法部分归组件/方法，共用预算与记录 |
| `runtime/native_policy`、`robot_cells`、`cell_kernel` | 代码执行、IPC、隔离与环境桥 | 已有共享关系继续收敛；保留不同代码 API |
| `runtime/recovery` | 恢复动作执行、预算和回执 | 恢复策略归 intervention，原生状态归 integrations |
| `runtime/supervision` | 当前监督实验部署/运行 | Python 化其流程后再退出大型 Shell |
| `runtime/evaluation` | 公平评测、原生评分和分支验证 | 原生适配/HTTP/数据写入移出；privileged oracle 与模型隔离 |
| `runtime/datasets` | 对话/机器人训练导出与独立聚合 | 保留；去掉主路径上的旧格式自动迁移 |
| `runtime/launch` | 进程启动、解释器、端口与部署 | 不决定算法与实验取样；默认参数归 config |
| `runtime/validation` | 运行资源/相机/监督连通检查 | 保留，补跨入口一致的 preflight |
| `integrations/benchmarks` | benchmark 加载及公共生命周期 | 原生控制、观测、状态、渲染子域继续保留 |
| 其 `codecs/control/observations/state/motion` | 原生到公共契约转换 | 是不同职责，不因文件多而压成一个 benchmark 文件 |
| 其 `references/rendering/sim_imports` | 参考格式、渲染修复、仿真导入适配 | 明确属于 adapter；不装入可学习先验 |
| `integrations/models`、`servers` | 模型加载、输入输出与策略服务 | 保留，权重另下载 |
| `integrations/providers` | 模型服务协议与认证 | 按协议归组，统一调用记录信封 |
| `integrations/transport`、`inference` | 网络/IPC 传输 | 保留，不放方法调度 |
| `integrations/isolation` | 进程隔离实现 | 和 Runtime 执行机制合作，不拥有研究策略 |
| `config` | 配置数据、schema、默认值、静态模板 | 移出组件构造；区分部署、实验和能力配置 |
| `cli` | 命令解析、参数适配、输出 | 不继续按论文堆新完整入口；现有 handlers 可逐步统一装配 |
| `cli/scripts` | 短命令包装 | 当前很薄；先保留，不把复杂 Shell 搬进来 |
| `analysis` | 记录读取、统计、训练/视频读取视图 | 保留；读格式基础设施必要时独立成子包 |
| `ui/static` 与 UI 服务 | 展示和查询接口 | 保留与执行层的分离；新增 Campaign 聚合页属于展示扩展 |
| `assets` | 下载、校验、资源准备 | 目前只有 5 个 Python 文件，不值得单独搬目录；可之后并入 integrations/assets |
| `utils/io/image/validation` 等 | 无业务依赖的基础能力 | 保留；避免把机器人参数、语义修复策略当 utils |

## 顶层建议

保留现有顶层包，不新建平行研究框架。下面是职责目标，不是要求立即逐字建出所有目录：

```text
openrsi/
  core/                    最小共同契约
  components/              agent / context / memory / detection / intervention
                           actions / perception / tools / planning（活动计划状态）
  methods/                 内层与外层 workflows；参考方案的 presets
  runtime/                 assembly / execution / services / code execution
                           recording / datasets / evaluation / launch
  integrations/            benchmarks / models / providers / transport / isolation
  config/                  schemas、默认值、prompts、profiles、experiments、launch
  cli/                     命令与参数入口
  analysis/                读记录与统计
  ui/                      展示
  assets/                  小型资源准备模块，暂保留
  utils/                   纯基础设施
```

实际协作关系：

```mermaid
flowchart TB
    C[CLI + 配置] --> A[Runtime 装配]
    A --> O[外层 Method：探索 / 冻结 / 评测]
    O --> T[Trial Executor]
    T --> I[内层 Method：直控 / 委托 / 监督 / 代码执行]
    I --> R[Runtime 执行：预算 / 取消 / 单写者 / 记录]
    R --> P[Components：决策 / 记忆 / 感知 / 检测 / 原语]
    R --> E[Integrations：LLM / Policy / Benchmark]
    R --> D[运行交互与控制记录]
    D --> F[终结服务：媒体 / 训练导出]
    D --> U[Analysis → UI]
    O --> K[KnowledgeProvider：快照 / 冻结 / 验证]
```

最值得新增的内容是 `Robot/Sensor/Control` 描述、`Outcome/Budget/Cancel`、`KnowledgeSnapshot` 契约；可以放在现有 core 中。`planning` 与 `assembly/recording` 只是内部职责归组，不需要新的服务框架或全局插件总线。

## 应当合并、应当保留、可以删除的边界

| 动作 | 对象 | 前提 |
| --- | --- | --- |
| 合并 | 完全相同的 RoboCasa 工厂、状态转换、响应校验和评测辅助函数 | 输入、输出、异常与 privileged 可见性保持一致 |
| 合并机制 | 重复的 deadline、预算、worker 清理、交互记录、资源预检 | 保留原有重试策略和执行约束 |
| 拆分 | 大型 host、branching、ICLAgent、code_dialogue、Python primitives | 按计算/协议/执行/流程拆，不按任意行数切块 |
| 保留独立 | memory 与 context；detection 与 intervention；methods 与 runtime；services 与 transport | 生命周期和职责不同 |
| 保留独立 | 不同控制算法、不同 provider wire 协议、不同知识内容格式 | 用共用契约组合，不抹平语义差异 |
| 审定后删除 | 无当前用途的旧格式兼容、重复旧入口 | 查清动态入口、现行 CLI 与样例后删除；不新增转发别名 |
| 可清理生成物 | 只剩 `__pycache__` 的旧 `integrations/hexashell`、`integrations/pyrualean` 目录，以及过期 build 缓存 | 当前看见的旧目录不是仍在版本管理中的方法源码；本次未删除 |
| 必须保留 | 版权、LICENSE、NOTICE、迁入来源 | 重命名时同步文件路径，不删作者信息 |

### A12：历史兼容不应该继续渗入正常读写

`recording_migration.py`、`recording_names_migration.py`、`datasets/robot_migration.py` 仍有调用方。尤其训练 finalize 会检查旧格式并调用 `upgrade_robot()`。按照此前“不用兼容历史目录”的方向，可将纯历史升级移出正常导出路径；当前格式的附件整理/重命名若仍是有效操作，保留为明确维护命令。

`cli.dispatch` 和 `run_legacy` 也不能直接删除：当前大型监督流程仍靠它们启动。应先迁移真实能力，再删除入口和对应测试/文档，避免只是把支持范围缩小却称为清理。

### A14：项目根目录与外部资源

| 根目录/文件 | 角色与结论 |
| --- | --- |
| `environment/` | 安装、版本锁定、烟测。保留独立环境，不把仿真依赖塞进主环境；其中训练检查脚本可作为工具入口复用，但本轮不迁移 |
| `environment/migrations/` | 反向移除旧补丁，不是新安装应用补丁；与现行适配区别说明 |
| `environment/apply-robotwin-compat.py` | 仍由安装脚本调用，会修改安装环境中的 MPLib 条件；这是文档声明的官方兼容例外，不是只改配置。应明确标识和记录版本，不宣传为完全没有第三方修改 |
| `third_party/` | 4 个子模块与按清单下载的源码。RPent 子模块登记存在，但本次 Python 导入扫描没有发现直接 `import rpent` 的运行依赖；不能仅凭目录名认为运行时调用其整套方法 |
| `data/` | 模型、资产、任务包、知识与聚合训练集；Git 忽略，运行时另行准备 |
| `runs/` | 原始运行证据、诊断和本次审查产物；不属于 package |
| `.venv/.venvs/.tools` | 本地解释器与工具链；不计入项目算法源码体积 |
| `build/openrsi.egg-info` | 本地构建产物，不能当成第二套源码进行迁移 |
| `docs/` | 当前指南、历史验收、示例与图片视频；保留历史证据，明确日期，最终实现后更新架构图 |
| `licenses/` | 来源与许可。检查文件映射和分发元数据，不为统一命名移除原方法出处 |
| `pyproject.toml` | 目前 version 仍为 `0.1.0`，分支为 v0.3；这不影响分支运行，但发布版本应明确。optional extras 混合功能名与方法名，可逐步按功能域整理 |

`config/benchmark-dependencies.json` 约 432 KB，主要是版本和文件摘要；`config/assets/libero_reference_memory.json` 约 119 KB，是 URL/path/size/hash 下载清单，不是内置经验正文。不能把这些清单当成模型或先验数据直接删掉。

`utils/paths.py` 根据包位置推导仓库根，启动脚本和数据默认位置也依赖这一假设。当前按源码 checkout 使用可以成立；如果要支持普通 wheel 安装，应将 package resources 与 workspace/data/results 根分开。这是发布能力的边界，不是已经验证的源码运行故障。

## 分阶段调整与验收

| 阶段 | 工作 | 最小验收 |
| --- | --- | --- |
| 1：低层收敛 | 修复 perception→tools 反向依赖；提取相同函数；通用 action spec；配置实例化移出 | 原生状态/动作转换同值；旧方法观察与工具结果不变；配置 dry-run 不启动服务 |
| 2：执行收敛 | code_dialogue/ICL/工具执行的预算、取消、记录分离；host 拆原生适配 | 一段代码内执行多步、超时回收、部分动作失败、零步拒绝都准确记账 |
| 3：外层组合 | 通用 knowledge provider、trial outcome、executor 接入 | 方法 A 写知识→冻结→方法 B 只读使用；新 trial 新状态；异常 trial 独立有记录 |
| 4：数据闭环 | robot descriptor、记录与 finalize 分离、UI 父子实验查询 | 同 benchmark 不同方法相机标识与动作 schema 一致；LeRobot 频率/帧动作对齐；真实 LLM 交互不丢失 |
| 5：退出冗余 | 用 Python 流程覆盖 Shell 独有功能；去历史兼容；整理目录/命名/说明 | 先做功能映射表，再删除；CLI 配置样例与许可清单同步，无旧实现回退依赖 |

结构变化不需要每次跑完整轨迹。先用适配器合同测试和短片段覆盖每条不同执行路径；涉及运动控制/相机/仿真状态时，再在真实 benchmark 上做有限控制步验证。八个方法的论文机制仍需按各自验收条件单独验证，不能拿一次成功抓取替代。

## 本轮检查结果与架构测试需要补充的内容

执行命令：

```bash
.venv/bin/python -m pytest \
  tests/test_architecture.py \
  tests/test_component_roles.py \
  tests/test_common_capabilities_audit.py \
  tests/test_empty_defaults.py -q
```

结果：**43 passed，1 warning，5.05 秒**。其中 `current_limit` 测试是对已知限制的复现，不代表相应功能已通过验收。本轮没有重新运行全量测试，也没有声称新增真实轨迹验证。

当前架构测试没有覆盖的关键点：

1. 只按 `openrsi.*` 字符串检查顶层导入，没有解析相对导入；不检查 components 内感知到 tools 的反向依赖。
2. 不禁止 config 创建算法对象，也不禁止 methods 创建 timer/直接执行工具。
3. 不检验所有 benchmark 的 control/sensor 元数据完整性。
4. Python 扫描不覆盖 2,586 行监督 Shell 中的流程策略。
5. 不证明任意方法能作为 TrialExecutor 组合，也不保证 error/unscored trial 有独立结果。

本轮静态依赖图发现 7 个强连通组，包括记录/导出、感知/工具、CLI、Live reader、benchmark factory、adapter registry 与 reference checker。函数内惰性导入会计入，不能把它们都当作启动故障；优先处理感知/工具和记录/导出这两处职责反向依赖。其余可在对应模块整理时通过提取公共定义或显式注入解决。
