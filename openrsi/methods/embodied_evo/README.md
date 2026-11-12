# EmbodiedEVO

探索阶段通过持久代码执行获取物理反馈，Agent 写入 Skill/Lesson；冻结后由新会话只读使用知识。默认设置为 Playground 单次执行。

## 本方法的设置

直接编辑 [settings.json](settings.json)。`method.json` 仅描述已有入口，用于 `openrsi methods list/show`，不启动服务。这里的设置是可编辑的方法起点；`config/` 中已有实验预设继续保留各自的实验条件。

| 字段 | 作用 |
| --- | --- |
| `code_session.phase` | playground 或 test |
| `knowledge_root` / `frozen_root` | 可写知识与冻结知识的分离目录 |
| `max_executions` / `max_steps` / `wall_timeout` | cell、动作、时间预算 |
| `publication` | agent 或 external，决定谁发布知识 |
| `agent.policy.allowed_tools` | Python 执行、知识读写和冻结工具 |

## 实现与扩展

`method.name` 选择公共 Agent 内循环，无需专用 workflow 文件。代码执行在 `execution/code/session`；知识文件、权限和冻结在 `memory/knowledge`；跨场景探索/测试在 `orchestration/campaign`。修改学习策略主要修改 Agent 指令、工具和外层 Campaign，而不是复制代码执行器。

## 使用

```bash
python -m openrsi agent --config openrsi/methods/embodied_evo/settings.json --dry-run
python -m openrsi campaign --config openrsi/config/embodied_evo.campaign.yaml --dry-run
```

Test 需要已有冻结知识：同时修改 phase、权限工具和知识目录，不能只改一个字段。默认 LIBERO 单次样例不提供同场景 reset；RoboDojo 的支持范围见 docs/emerge-embodied-evo.md。知识可复用性需要新场景、新会话的对照实验。

创建自己的方法见 [示例](../example/README.md)；整体扩展边界见 [方法指南](../README.md)。
