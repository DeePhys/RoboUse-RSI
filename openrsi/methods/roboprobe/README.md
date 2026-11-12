# RoboProbe

LLM 直接产生关节或末端控制目标；执行器根据机器人约束执行并返回反馈。`settings.json` 给出明确的任务与 layout 列表，`--mode` 选择控制表示。

## 本方法的设置

直接编辑 [settings.json](settings.json)。`method.json` 仅描述已有入口，用于 `openrsi methods list/show`，不启动服务。这里的设置是可编辑的方法起点；`config/` 中已有实验预设继续保留各自的实验条件。

| 字段 | 作用 |
| --- | --- |
| `tasks[].name` | RoboDojo 任务名 |
| `tasks[].layouts` | 明确列举的布局，不推断连续范围 |
| `tasks[].dimension` | 评估维度 |
| CLI `--mode` | eef 或 joint |
| CLI `--seed` / `--max-steps` | 随机种子和动作预算 |

## 实现与扩展

`execution/policies/motion/eef.py` 与 `joint.py` 提供两种决策协议，`runtime/hosts/motion/` 将其连接到 `MotionPlanningWorkflow`。运动学和目标编译位于 `robotics`，数据契约位于 `core`。修改目标生成在 Agent，修改可达性和运动检查在 Robotics/Evaluation。

## 使用

```bash
python -m openrsi evaluate motion --manifest openrsi/methods/roboprobe/settings.json --mode eef --data-root data/robodojo --output runs/roboprobe --dry-run
```

dry-run 不能证明机器人动作可达。效果验收需检查实际动作、拒绝/错误回执及原生任务评分；关节与末端模式分别比较。

创建自己的方法见 [示例](../example/README.md)；整体扩展边界见 [方法指南](../README.md)。
