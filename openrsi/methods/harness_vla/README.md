# HarnessVLA / RPent

规划器调用冻结的 VLA 与解析运动原语，并读取任务经验。默认设置是已有 LIBERO-PRO 运行方案的可编辑副本；它是一次任务执行，不自动执行探索外循环。

## 本方法的设置

直接编辑 [settings.json](settings.json)。`method.json` 仅描述已有入口，用于 `openrsi methods list/show`，不启动服务。这里的设置是可编辑的方法起点；`config/` 中已有实验预设继续保留各自的实验条件。

| 字段 | 作用 |
| --- | --- |
| `agent` / `bindings.operator` | 规划器和调用协议 |
| `policies` / `services.policy` | 冻结 VLA、权重及动作布局 |
| `service_tools` / `skills` | 开放的解析原语和组合技能 |
| `experience` | 经验目录、evaluate/explore 访问模式 |
| `memory` | 当前任务的交互历史选择 |

## 实现与扩展

`AgentWorkflow` 组合能力，`execution/policies` 和 `execution/skills` 调用策略，`memory/storage` 和 `memory/context` 提供经验。探索使用 `orchestration/campaign/exploration`；知识提炼位于 `memory/distillation`。没有专用算法的地方直接使用公共实现。

## 使用

```bash
python -m openrsi agent --config openrsi/methods/harness_vla/settings.json --dry-run
```

VLA、感知模型和经验语料必须与任务匹配。探索、经验冻结和测试需要独立协议；默认小样例不能证明论文效果。探索入口和只读测试见 docs/memory-guided-exploration.md。

创建自己的方法见 [示例](../example/README.md)；整体扩展边界见 [方法指南](../README.md)。
