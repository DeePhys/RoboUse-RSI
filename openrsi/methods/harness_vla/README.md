# HarnessVLA：用经验组合原语与 VLA

`harness_vla` 让 Agent 按需读取经验，在感知／运动原语和固定 VLA 之间选择操作。当前轨迹保存工具反馈，跨轮知识库存放任务经验与全局规则。默认直接执行；探索和总结由两个独立开关选择。

## 准备与运行

默认 [settings.yaml](settings.yaml) 使用 LIBERO-PRO、原生模型工具会话、Pi0.5 与 SAM3。按 [LIBERO-PRO 指南](../../../docs/libero-pro.md)准备仿真、模型权重和服务环境，再修改 [runtime.yaml](runtime.yaml) 中的连接与路径。

```bash
python -m openrsi methods run harness_vla --dry-run
python -m openrsi methods run harness_vla
python -m openrsi ui runs
```

默认经验库为源码外的空库，不附带学习好的解法。已有经验须显式设置目录。RoboDojo 使用匹配的原语与权重配置，见[原生工具部署](../../../docs/native-tool-setup.md)；不能只替换 benchmark 名而沿用 LIBERO 的动作接口。

## 配置位置

| 修改内容 | settings.yaml 中的位置 |
| --- | --- |
| 环境、任务与模型名称 | `environment`、`model` |
| 控制指令和允许的工具 | `components.controller.agent` |
| 公共原语 Schema | `defaults` 引用的工具预设 |
| VLA 与观测格式 | `components.vla.execution.policies` |
| 分割服务和相机 | `components.executor.execution.perception` |
| 策略 Skill 的预算和停止规则 | `components.executor.execution.skills` |
| 在线历史与经验库 | `components.history.memory`、其中的 `experience` |
| 物理步、决策和工具预算 | `components.executor.execution` |
| 探索、总结与次数 | `components.exploration.learning` |

[prompts/controller.md](prompts/controller.md) 是主 Agent 指令。`pi0_pick` 等 Skill 是已有策略调用与停止规则的组合；停止启发式不证明抓对物体或完成任务，Agent 仍需读取观测。

## 当前记忆与跨轮知识

当前轨迹使用完整工具交互：请求、前后观测、实际步数和内部 trace。经验库使用分层文件：

```text
MEMORY.md                       全局和任务类索引
 global/*.md                    通用操作、感知、失败经验
 task-family/*.md               任务类经验
 task-specific/<cell>.json      成功尝试的审计
 task-specific/<cell>_recipe.jsonl
 _internal/inbox/<cell>/*.md     当前探索的草稿
```

Agent 通过 `read_text_file/list_dir` 按需读取，不默认把整个经验库塞进上下文。评测只读；探索只允许写自己的草稿区。读取记录路径和内容哈希。发布保留原正文、累计证据并另存冲突内容，成功配方和失败教训分别处理。

## 探索、总结和只读测试

`components.exploration.learning` 默认设置：

```yaml
explore_before_execute: false
summarize_experience: false
attempts: 3
distiller_role: distiller
```

- 两项关闭：只执行一次任务。
- 开启 `explore_before_execute`：先探索，再冻结知识，用新会话只读执行。
- 开启 `summarize_experience`：从尝试证据调用提炼器，校验草稿后发布。
- 只开启总结：执行并更新经验，没有额外测试阶段。

总结需绑定 `distiller` 模型角色，或提供实现 `extract(...)` 的程序提炼器。关闭总结时不调用提炼模型；没有可发布知识时不能把空快照当作学习成果。配置示例见 [learning_exploration.yaml](../examples/learning_exploration.yaml)。

[campaign.py](campaign.py) 只将这些设置转换为公共阶段配置；执行、提炼、权限和冻结分别由 Orchestration、Learning 和 Memory 提供。同任务重跑与未见场景迁移应分开报告。

## 冻结计划与结果查看

包含真实分割、定位与成功执行证据的轨迹，可以通过 `openrsi memory freeze` 生成相对动作计划；重放时重新定位，使用相对偏移，不重复旧绝对坐标。准备和重放配置见[原生工具指南](../../../docs/native-tool-setup.md)。

UI 的 LLM 中查看经验读取和工具选择，Policy 中查看 VLA 输入输出，Benchmark 中查看实际执行及原生评分。实验记录中的经验快照用于确认测试期间知识未改变。

原生 SDK 管理会话历史，不能附加结构化 Agent 的 WorkingContext。模型调用、工具接口和冻结计划的实现不等同于已复现论文成功率。该参考实现的 RPent 来源及修改范围见 [NOTICE](../../../licenses/RPent-NOTICE.txt)。
