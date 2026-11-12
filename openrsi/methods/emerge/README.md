# EMERGE-Policy

主 Agent 维护计划和恢复分支，感知、监控、验证等角色提供证据。默认设置启用 LIBERO 的任务/恢复编排与受监控动作执行；独立感知委托需另外配置感知角色。

## 本方法的设置

直接编辑 [settings.json](settings.json)。`method.json` 仅描述已有入口，用于 `openrsi methods list/show`，不启动服务。这里的设置是可编辑的方法起点；`config/` 中已有实验预设继续保留各自的实验条件。

| 字段 | 作用 |
| --- | --- |
| `emerge.orchestration` | 角色协调和历史压缩 |
| `monitor_every_steps` / `monitor_tolerance_rad` | 监控频率和跟踪误差 |
| `perception_role` / `geometry_tool` | 感知委托和公开几何工具 |
| `emerge.max_recoveries` | 局部恢复预算 |
| `agent.policy.allowed_tools` | 计划、模式切换与执行工具 |

## 实现与扩展

`orchestration/workflows/emerge.py` 决定前置检查、执行中监控和后置验证；`orchestration/planning/emerge.py` 保存计划与恢复状态；`orchestration/assembly/emerge.py` 绑定角色；`evaluation/verification/emerge.py` 提供独立验证。修改本目录的配置即可选择这些组件和角色设置；新验证算法放 Evaluation，新编排放 Orchestration。

## 使用

```bash
python -m openrsi agent --config openrsi/methods/emerge/settings.json --dry-run
```

dry-run 只检查装配。实际运行需要 LIBERO 与模型服务；RoboDojo 可用原有实验预设，并按配置契约选择角色能力。改变任务计划、进入恢复分支、恢复父目标均应留下对应证据。

创建自己的方法见 [示例](../example/README.md)；整体扩展边界见 [方法指南](../README.md)。
