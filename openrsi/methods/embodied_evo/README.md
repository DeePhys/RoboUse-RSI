# EmbodiedEVO

方法 ID：`embodied_evo`。配置入口：[settings.yaml](settings.yaml)；部署配置：[runtime.yaml](runtime.yaml)。

探索阶段通过持久代码执行获取物理反馈，Agent 写入 Skill/Lesson；冻结后由新会话只读使用知识。默认设置为 Playground 单次执行。

## 本方法的设置

实验参数集中在 [settings.yaml](settings.yaml)，服务连接和资源路径位于 [runtime.yaml](runtime.yaml)。`method.yaml` 只保存名称和简介。设置位于 `components.<名称>`，`roles` 绑定五类功能职责；公共接口通过 `defaults` 加载。完整结构见 [配置指南](../README.md)。

本方法的组件：`loop`、`controller`、`history`、`executor`。共享职责不会额外发起调用。

| 字段 | 作用 |
| --- | --- |
| `code_session.phase` | playground 或 test |
| `knowledge_root` / `frozen_root` | 可写知识与冻结知识的分离目录 |
| `max_executions` / `max_steps` / `wall_timeout` | cell、动作、时间预算 |
| `publication` | agent 或 external，决定谁发布知识 |
| `components.controller.agent.allowed_tools` | Python 执行、知识读写和冻结工具 |

## 实现与扩展

`method.name` 选择公共 Agent 内循环，无需专用 workflow 文件。代码执行在 `execution/code/session`；知识文件、权限和冻结在 `memory/knowledge`；跨场景探索/测试在 `orchestration/campaign`。修改学习策略主要修改 Agent 指令、工具和外层 Campaign，而不是复制代码执行器。

## 使用

```bash
python -m openrsi methods run embodied_evo --dry-run
python -m openrsi methods run embodied_evo
```

Test 需要已有冻结知识：同时修改 phase、权限工具和知识目录，不能只改一个字段。默认 LIBERO 单次样例不提供同场景 reset；RoboDojo 的支持范围见 docs/emerge-embodied-evo.md。知识可复用性需要新场景、新会话的对照实验。

创建自己的方法见 [示例](../example/README.md)；整体扩展边界见 [方法指南](../README.md)。

## 提示词和记忆

具体入口、可配置字段和输出格式见 [八种方法的代码核对](../../../docs/method-context-design.md)。这些入口按实际运行协议区分；不支持的组合不会自动降级。

## 按职责修改

`settings.yaml → components.controller.agent.allowed_tools` 声明 Agent 可见工具；`settings.yaml → components.controller.agent.instructions_file` 指向控制指令；`components.executor.execution.code_session` 管理阶段、知识目录和代码执行预算，`components.executor.execution.max_policy_steps` 管理机器人步数预算。知识写入、冻结、只读访问仍由公共库执行。
