# OpenRSI 架构审查后的调整

> 历史审查记录，描述当时版本。当前架构见 [代码架构](../../openrsi/README.md)，当前支持边界见 [功能支持](../capabilities.md)。

基于 [全盘架构审查](architecture-review-20261105.md)，在 `xzx/user/openrsi_v0.3` 的现有工作区上实施。保留修改前已有工作，不改第三方源码，不引入模型、benchmark 资产或历史知识。本次未提交或推送 Git。

## 调整后的职责

```text
CLI → Config：加载、归一化、纯校验
        ↓
Runtime / assembly：构建组件、注入服务与权限
        ↓
Methods：操作顺序、反馈分支、停止条件
        ↕ core 中的执行协议
Runtime：调用、预算、取消、真实执行、记录
        ↙                         ↘
Components：算法与工具契约       Integrations：模型、benchmark、wire 协议

Campaign → 独立 Trial → KnowledgeProvider → 冻结 → 独立测试
日志 writer → finalize → 媒体 / 训练数据
```

这里的箭头表示调用协作，不表示所有层可以相互导入。Methods 只依赖执行协议；配置不构建运行组件；纯 IO、脱敏不依赖日志运行层。

## 已实施的改动

| 审查项 | 具体调整 | 验收关注点 |
| --- | --- | --- |
| A01：核心动作布局 | `ActionSpec`、`ActionSpace` 显式接收通道；RoboDojo 通道移到机器人配置 | 4 维其他机器人可编码、解码；14 维旧方法仍通过回归 |
| A02：感知反向依赖 | 感知复用 `robot_state.gripper_opening`，夹爪包络移到机器人配置 | perception 不再导入 tools；原有状态缺省行为保留 |
| A03/A04：代码工具与流程 | 工具契约留在 components；执行器、程序执行与防护放入 `runtime/code_execution`；模型编码放入 integrations | 多轮代码调用、工具反馈、重试、提醒、格式错误与终止顺序 |
| A04：方法扩展 | `CodeDialogueWorkflow` 通过 `CodeDialogueContext` 操作 Runtime，注册为 `code_dialogue` | 工作流不创建线程、不直接发送 HTTP；执行结果确实进入下次模型输入 |
| A05：评测重复实现 | RoboCasa 环境工厂、单样本响应校验、抓取对象读取、分支快照收敛为共享实现 | 提取前对相同函数做 AST 比对；保留各类评测的不同执行规则 |
| A06：配置装配 | pipeline、Agent policy、代码会话构建移入 `runtime/assembly`；记忆与 grasp-stop 参数使用纯校验；benchmark 路径与观测声明归 Config | dry-run 不启动模型或仿真；现有配置示例可校验 |
| A07：计划与知识 | 活动计划栈移到 `components/planning/state.py`；`code_session` 独立于论文方法名 | 普通 Agent 可用 Skills/Lessons；自定义工作流通过能力接口装配验证器 |
| A07：知识生命周期 | `KnowledgeProvider.bind/freeze/verify`；两种现有存储由 Runtime provider 适配，Campaign 不分支处理其内容 | 冻结、跨场景只读验证、篡改检测及用户 provider 注入 |
| A08：Trial 结果 | 每个实际启动的 Trial 写 `trial-result.json`；异常保留身份、原因与未知评分 | 基础设施异常为 `success: null`，不计入有评分的任务成功率 |
| A09/A16：记录与 IO | recording 改为包；writer、附件、交互、命名、finalize 分工；原子 JSON 和脱敏移到 utils | 替换失败保留旧文件；原日志、媒体、训练数据和 UI 读取回归 |
| A10：LIBERO-PRO 时间基准 | 将显式 `control_freq` 传入原生环境，同时暴露给控制记录；默认 20 Hz 与原生构造默认值一致 | 测试使用 17 Hz，确认原生配置与记录读取相同；无配置的环境仍不伪造 FPS |
| A11：生命周期 | 本地 policy 启动前检查权重/tokenizer；ServiceRuntime 等待在途调用有期限，并提供取消信号 | 缺文件时无子进程、无日志；超时不在执行中关闭环境；随后可在调用线程清理 |
| A12：历史格式 | 删除自动训练格式升级路径和旧机器人图片升级模块 | 旧格式明确报错，原文件不变；当前格式终结仍幂等 |
| A15：架构测试 | 导入检查覆盖相对导入与 `from ... import module`；增加 perception/tools 和 methods 执行机制边界 | 防止文件迁移后再次引入反向依赖 |

方法的工具行为、模型消息内容和原生评分没有因为目录迁移而改成另一套算法。版权头和许可证保留，拆出的 PyRUA-Lean/RoboProbe 代码已补入 `licenses/integration-sources.json`。

## 使用上的变化

CLI 命令名称保留。现有 Python 调用与自定义配置需要按下面更新，不提供旧入口别名：

| 原入口 | 当前入口 |
| --- | --- |
| `PipelineConfig.build_memory()` 等 | `runtime.assembly.pipeline.build_memory(config)`；同理 context/monitor/intervention |
| `config.agent.decision_policy` | `runtime.assembly.agent.decision_policy` |
| `components.memory.plan_stack` | `components.planning.state` |
| `components.tools.python_cells.cells.ArmToolkit` | `runtime.code_execution.toolkit.ArmToolkit` |
| `components.tools.python_cells.program/sandbox` | `runtime.code_execution.program/sandbox` |
| `methods.workflows.code_dialogue.run_openai_agent` | `runtime.code_execution.dialogue.run_openai_agent` |
| `config.native_methods` | `config.execution_features` |
| Agent 配置的 `embodied_evo: {...}` | `code_session: {...}`；`method.name: embodied_evo` 参考预设名仍保留 |
| `RoboDojoActionSpec(...)` | `ActionSpec(channels=..., ...)` |
| `runtime.recording.atomic_json/redact` 的内部使用 | `utils.io.json.atomic_json` / `utils.redaction.redact` |

`from openrsi.runtime.recording import ExperimentRecorder` 保持不变，实际实现由单文件变为包。实验交互与训练数据的现行保存格式不因此改版。

服务关闭的边界：默认最多等待在途调用 30 秒；超时发出取消信号并报错，之后需在调用结束时再次关闭。不会强杀任意 Python 线程，也不会把仿真清理偷偷搬到后台线程。适配器自己的网络请求和 `close()` 仍须有相应超时；不能把这个改动描述为所有第三方调用已支持强制中断。

## 尚未完成的审查建议

这些项目保留为明确的后续工作，本轮没有将其标为已解决：

| 范围 | 当前状态与下一步验收 |
| --- | --- |
| ICL、完整监督 Shell、大型 RoboCasa/RoboTwin host | 仍有混合职责。尤其 `supervision/driver.sh` 包含尚未逐项迁移的成对实验、异步监督与提炼流程，需要先做行为等价验收，再替换或删除 |
| `core/robot_results.py`、部分 Python 机器人原语 | 仍含面向模型的呈现与算法包装；进一步拆分须保持实际回传给 LLM 的语义与原语执行次序 |
| 全部运行器的预算与取消 | 尚未统一为同一基础协议；本轮只增加 ServiceRuntime 的取消传递与有期限等待。Campaign 内置 executor 仍为 Agent / Exploration |
| 完整 SensorSpec / ControlSpec | 本轮修复 LIBERO-PRO 的频率缺口，未宣称所有 benchmark 的单位、坐标系、时间戳与传感器契约已统一 |
| 服务分类与工具描述 | 服务日志分类仍有基于操作名称的判断；各 wire 协议仍分别存在。需要显式描述与转换，不能直接合并不同含义的同名工具 |
| 安装路径、第三方兼容与其余静态依赖环 | 现有部署约束仍在；本轮未完成所有 wheel 安装布局或所有环境组合验收。剩余静态环已写入本地证据，静态环不等于导入即失败 |
| 现行日志维护命令 | 附件整理与顺序命名维护仍保留；它们有现用入口，不当作废弃模块直接删除 |

## 验证与回溯

最终全量回归：**1,167 passed，6 subtests passed，221.85 秒**。24 个警告来自第三方 pytest/fork 弃用提示及测试夹具故意缺失控制频率或完整训练 transitions 的降级路径；没有测试失败。Ruff、`git diff --check`、新增子包发现及许可索引路径检查均通过，Agent / Campaign 两条 CLI dry-run 通过。

本轮自有 Python 代码相对修改前快照净减少 **196 行**（包含注释与空行，不计测试与文档）。这里的测试是本地单元/集成与 CLI dry-run，不包含真实 LLM 服务或新仿真轨迹，不能替代八个方案的论文复现验收。

本地证据位于 `runs/architecture-adjustment-20261105/`，不发布为框架资源：

- `before.tar.gz`、`before-status.txt`：本轮修改前快照，包含原有未提交工作。
- `changes.json`：相对此快照的逐文件修改、迁移与删除清单。
- `dependency-cycles.json`：当前静态依赖环。
- 最终测试、CLI dry-run 与检查日志。
