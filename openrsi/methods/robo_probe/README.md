# RoboProbe

方法 ID：`robo_probe`。配置入口：[settings.yaml](settings.yaml)；部署配置：[runtime.yaml](runtime.yaml)。

LLM 直接产生关节或末端控制目标；执行器根据机器人约束执行并返回反馈。`runtime.yaml` 给出明确的任务与 layout 列表，`--mode` 选择控制表示。

## 本方法的设置

实验参数集中在 [settings.yaml](settings.yaml)，服务连接和资源路径位于 [runtime.yaml](runtime.yaml)。`method.yaml` 只保存名称和简介。设置位于 `components.<名称>`，`roles` 绑定五类功能职责；公共接口通过 `defaults` 加载。完整结构见 [配置指南](../README.md)。

本方法的组件：`history`、`policy`。共享职责不会额外发起调用。

| 字段 | 作用 |
| --- | --- |
| `tasks[].name` | RoboDojo 任务名 |
| `tasks[].layouts` | 明确列举的布局，不推断连续范围 |
| `tasks[].dimension` | 评估维度 |
| CLI `--mode` | eef 或 joint |
| CLI `--seed` / `--max-steps` | 随机种子和动作预算 |

## 实现与扩展

`methods/robo_probe/policy/eef.py` 与 `joint.py` 提供两种决策协议，`runtime/hosts/motion/` 将其连接到 `MotionPlanningWorkflow`。运动学和目标编译位于 `robotics`，数据契约位于 `core`。`components.policy.execution.policy_factories` 指定 joint/eef 策略，复制方法后指向新的目录。修改目标生成在本方法的 policy，修改可达性和运动检查在 Robotics/Evaluation。

## 使用

```bash
python -m openrsi methods run robo_probe --dry-run
python -m openrsi methods run robo_probe
```

dry-run 不能证明机器人动作可达。效果验收需检查实际动作、拒绝/错误回执及原生任务评分；关节与末端模式分别比较。

创建自己的方法见 [示例](../example/README.md)；整体扩展边界见 [方法指南](../README.md)。

## 提示词和记忆

具体入口、可配置字段和输出格式见 [八种方法的代码核对](../../../docs/method-context-design.md)。这些入口按实际运行协议区分；不支持的组合不会自动降级。

## 提示词修改入口

`settings.yaml → components.policy.execution.prompt_files` 选择 `joint`、`eef` 和可选任务补充文档。修改 `prompts/joint.md` 或 `eef.md` 即可调整主指令；`prompt_rendering.py` 只选择任务条件与绑定变量。`bimanual*` 仅在已有双臂实验开关启用时加载，默认不会改变任务。工具 schema 和机器人说明来自实际执行接口。
