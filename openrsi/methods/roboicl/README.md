# RoboICL

本目录配置专家示范与 anchored interaction memory 的组件组合。`settings.json` 是 1-shot 的启动配置；改 `options.shots` 为 `0` 就是无示范对照。方法不要求提炼 Skill/Lesson，也不更新模型参数。

## 本方法的设置

直接编辑 [settings.json](settings.json)。`method.json` 仅描述已有入口，用于 `openrsi methods list/show`，不启动服务。这里的设置是可编辑的方法起点；`config/` 中已有实验预设继续保留各自的实验条件。

| 字段 | 作用 |
| --- | --- |
| `options.shots` | 专家轨迹数量，当前支持 0 或 1 |
| `options.reference` | 可选的已验证专家目录；没有内置 bundle 的任务需要显式填写 |
| `options.memory_strategy` / `memory_capacity` | full/anchored 历史及容量 |
| `options.action_horizon` | 动作块长度，须与 1-shot 参考的协议匹配 |
| `arguments[0]`、`options.seed/layout` | 任务及对照条件 |

## 实现与扩展

`runtime/launch/icl.py` 管理启动协议，`execution/policies/icl/` 组织模型请求并执行带反馈的动作块。历史选择复用 `memory/selection`，动作表示复用 `robotics/representations`，记录复用 `runtime/recording`。修改提示和动作块协议主要看 `execution/policies/icl/planner.py`、`requests.py`；修改 anchored 选择算法应放在 Memory。

## 使用

```bash
python -m openrsi launch --config openrsi/methods/roboicl/settings.json --dry-run
python -m openrsi launch --config openrsi/methods/roboicl/settings.json --set shots=0 --dry-run
```

外层 dry-run 仅预览启动命令。运行 1-shot 前必须准备任务对应的专家轨迹，不能把不同动作长度的示范直接拼入。比较时固定任务、seed、layout、模型和预算，检查记录中的示范来源与真正执行的动作。

创建自己的方法见 [示例](../example/README.md)；整体扩展边界见 [方法指南](../README.md)。
