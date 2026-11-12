# Spotter

策略持续执行，监督链路进行轻量筛查、专家确认、接管修复和修复后验证。此处设置是 RoboDojo 适配，不代表 RoboCasa 原论文实验。

## 本方法的设置

直接编辑 [settings.json](settings.json)。`method.json` 仅描述已有入口，用于 `openrsi methods list/show`，不启动服务。这里的设置是可编辑的方法起点；`config/` 中已有实验预设继续保留各自的实验条件。

| 字段 | 作用 |
| --- | --- |
| `method.settings.screening` / `screen_every` | 是否筛查以及筛查频率 |
| `method.settings.verify_repairs` | 修复后是否验证 |
| `supervision.bounded` | 是否允许筛查与下一窗口重叠 |
| `supervision.confirm_windows` / `max_interventions` | 升级确认与干预预算 |
| `bindings.screen` / `bindings.judge` | 轻量筛查器和专家模型 |

## 实现与扩展

流程位于 `orchestration/workflows/window_supervision.py`；并发执行在 `orchestration/supervision`；检测位于 `evaluation/detection`；恢复动作位于 `orchestration/recovery`。替换筛查算法不需要重写策略执行。修改升级规则可继承 WindowSupervisionWorkflow 并覆盖 make_gate。

## 使用

```bash
python -m openrsi serve robodojo --task general_pickup --seed 0 --layout 0 --data-root data/robodojo --results-root runs/spotter --port 19141 --rollout supervised --reviewer-config openrsi/methods/spotter/settings.json --headless --enable_cameras
```

上面的命令会实际启动仿真，要求对应解释器、已运行的策略服务及 screen/judge 服务。可以先用 `methods show spotter` 检查设置。验收应覆盖真实失败、确认、接管、修复验证和归还控制，而不只是成功轨迹。

创建自己的方法见 [示例](../example/README.md)；整体扩展边界见 [方法指南](../README.md)。
