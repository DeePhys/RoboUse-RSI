# 实验命名

本指南说明如何指定实验名称，以及 UI 和训练集合如何定位同一来源。命名只组织产物，不改变任务、seed 或方法行为。以下路径相对外部资产根目录；结果和训练集合也可分别设置 `ROBOUSE_RSI_RESULTS_ROOT` 和 `ROBOUSE_RSI_DATASET_ROOT`。默认目录分为“实验组 / 一次运行 / 单条轨迹”：

```text
runs/
└── robodojo-align_blocks-icl-anchor25/
    └── 20261104-143052-s0/
        ├── manifest.json
        ├── config.yaml
        ├── result.json
        ├── episodes/episode_000/
        └── artifacts/

data/datasets/default/sources/<experiment>--<run>/
├── source.json
├── llm/episode_000/
├── robot/episode_000/
├── robot_instruction/episode_000/
└── images/
```

| 内容 | 规则 |
| --- | --- |
| 实验名称 | `基准-任务-方法-关键变量`，例如 `robodojo-align_blocks-icl-anchor25` |
| 运行目录 | 本机时间 `YYYYMMDD-HHMMSS-s<seed>`；不知道种子或含多个种子时省略 seed |
| 同秒启动 | 自动追加短后缀，通过独占创建目录避免覆盖并发运行 |
| 轨迹 | 统一使用 `episode_000`、`episode_001` 等编号；探索方法的 cell / attempt 标识保存在元数据，经验产物保留自己的 cell 名称 |
| 详细参数 | 模型、推理档位、执行窗口、布局、预算等保存在 `config.yaml` |
| 运行结果 | 保存在 `result.json`，不因成功、失败或中断而重命名 |

ICL 默认区分 `full` 与 `anchor<间隔>`。这里的间隔取实际 `live_anchor_interval`，不是记忆容量。Agent 配置有 policy 能力时默认为 `tool-policy`，否则为 `direct`；这是命名默认值，用户自定义流程应设置明确的方法标签。监督入口使用 `supervised-policy`。

## 指定实验名称

ICL、Agent、探索、RoboDojo 仿真入口及 policy 评测支持 `--experiment-name`。名称使用小写字母、数字、`-` 和 `_`，最长 120 字符，不允许目录路径。

```bash
python -m robouse_rsi icl align_blocks --shots 0 \
  --memory-strategy anchored --action-horizon 10 \
  --experiment-name robodojo-align_blocks-icl-exec10

python -m robouse_rsi agent \
  --config robouse_rsi/recipes/experiments/native_tool_libero.yaml \
  --experiment-name libero-pro-pick-tool-policy
```

Agent / 探索 YAML 也支持：

```yaml
experiment:
  name: robodojo-align_blocks-tool-policy
  # 可选的命名元数据；不改变仿真配置、算法或实际随机种子
  benchmark: robodojo
  task: align_blocks
  method: tool-policy
  variant: baseline
  seed: 0
```

CLI 名称优先于 YAML。没有手动名称时，程序从配置中的基准、任务、方法生成；附着式环境未提供任务信息时，可以显式设置上述元数据。`--results-root` 指定自动生成目录的父目录；Agent / 探索 / policy 评测的显式 `--output` 仍表示精确输出路径。

## 查看与启动

`manifest.json` 的 `name` 是实验名称，`experiment` 保存命名字段，`run_label` 是本次运行目录名；`run_id` 仍是内部唯一标识。界面使用实验名称，并显示时间、种子和运行状态。日志附件与事件关联相对于运行根目录；训练文件路径相对于独立来源分片，样本中的图片路径相对于训练集合根目录。

只使用当前命名规范。界面要求 manifest 含 `experiment` 和 `run_label`，缺少这些字段的旧清单需显式整理。批量 ICL 的调度文件保存在 `runs/batches/` 下的命名批次中，子实验各自采用相同规则。批量监督使用 `--experiment-name` 指定实验组，每次启动创建新运行。专业评测与服务启动命令中显式指定的 `--output-dir` 按调用方给定路径执行。
