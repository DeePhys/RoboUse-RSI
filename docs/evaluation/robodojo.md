# RoboDojo · Generalization Random

下表区分了先期发布的 7 项任务汇总和 12 项 Generalization · Random 榜单。12 项数据来自各任务的原生回合判定；每个任务最多计划 25 个布局，已计分数因任务而异。

| 发布范围 | 汇总方式 | 结果 |
| --- | --- | ---: |
| 先期汇总，7 个任务，每项 25 回合 | 合并回合 | 91 / 175 = 52.0% |
| 榜单，12 个任务 | 先计算各任务成功率，再对 12 项等权平均 | 39.1% |
| 同一批榜单记录，12 个任务 | 合并全部已计分回合 | 116 / 246 = 47.2% |

先期报告同时给出 **3.60 美元/回合**的 API 费用估算。该报告没有随附七项任务的逐回合费用和计价表，复核这项费用仍需历史单价与对应回合记录。12 项榜单更新日期为 2026-11-29。

## 任务、布局和配置

环境 seed 固定为 0，每个任务计划使用布局 0–24。规划器为 GPT-6 Astra，通过 Codex 原生会话调用，推理强度为 high，决策上限为 100。底层 VPP2 策略使用 `joint2b_s100000`，每个 chunk 预测 32 步、执行 24 步；采样使用 Euler 10 步、shift 1、策略 seed 1。感知使用 SAM3。下表的步数上限是各任务的原生控制步预算。

| 任务 | 成功 / 已计分 | 步数上限 |
| --- | ---: | ---: |
| `stack_bowls_random` | 22 / 25 | 800 |
| `push_T_random` | 17 / 25 | 600 |
| `pack_objects_into_box_random` | 0 / 8 | 1300 |
| `fold_clothes_random` | 16 / 25 | 500 |
| `hang_mugs_random` | 0 / 8 | 800 |
| `sweep_blocks_random` | 1 / 16 | 1000 |
| `pour_liquid_into_cup_random` | 12 / 25 | 400 |
| `make_toast_random` | 8 / 25 | 1400 |
| `arrange_largest_number_random` | 12 / 25 | 1050 |
| `sort_nesting_dolls_by_size_random` | 1 / 14 | 1050 |
| `store_laptop_and_headphones_random` | 4 / 25 | 800 |
| `stack_blocks_random` | 23 / 25 | 550 |

例如，扫方块在 16 个已计分布局中成功 1 次，成功率为 6.25%。该任务触发了连续 8 个计分回合失败的暂停规则。计划数与计分数的差额包含未执行的布局；中断重试需要按尝试日志单独统计。公开 CSV 只包含最终计分回合。

参考工具与提示词对应 RPent 提交 `d59dbd2ba5ea2c440222ae200e5f451707e739cf`，冻结经验来自 `RLinf/RPent-memory` 的 `4675606a62d57dd339d829d1a41d8c8b2f7e9d0a`。各任务读取全局经验和可用的任务族经验。上述版本标识对应参考实现和记忆库，本次汇总没有记录 RoboUse-RSI 主仓库的执行提交。

## 从逐回合记录复算

[下载 246 个计分回合的 CSV](../results/robodojo-harness-vla.csv)。每行以 `task, seed, layout` 唯一标识一个回合。`success` 是原生成功判定（0 或 1），`steps` 是实际步数。模型调用数和输入、缓存输入、输出 Token 沿用原始记录；缓存输入已包含在总输入中。以下命令从仓库根目录执行，只需要 Python 标准库。

```bash
python3 - <<'PY'
import csv
from collections import defaultdict
from statistics import mean

tasks = defaultdict(list)
with open("docs/results/robodojo-harness-vla.csv") as f:
    for row in csv.DictReader(f):
        tasks[row["task"]].append(int(row["success"]))

for task, outcomes in tasks.items():
    print(f"{task:36} {sum(outcomes):2}/{len(outcomes):2}  {mean(outcomes):.2%}")
wins = sum(map(sum, tasks.values()))
scored = sum(map(len, tasks.values()))
print(f"任务等权平均 {mean(map(mean, tasks.values())):.1%}")
print(f"回合合并 {wins}/{scored} = {wins/scored:.1%}")
PY
```
