# RoboDojo · Generalization Random

HarnessVLA achieved a mean per-task success rate of **39.1%** across 12 Generalization Random tasks. Each task had up to 25 planned layouts. The environment scored each episode. Because tasks have different numbers of scored episodes, pooling episodes gives a different result from averaging the per-task rates.

| Release Scope | Summary method | Results |
| --- | --- | ---: |
| Initial report, 7 tasks with 25 episodes each | Pooled episodes | 91 / 175 = 52.0% |
| Leaderboard, 12 tasks | Unweighted mean of per-task success rates | 39.1% |
| Same leaderboard records, 12 tasks | All scored episodes pooled | 116 / 246 = 47.2% |

The estimated API cost for the report of the first 7 tasks is **$3.60 per episode**, with no publicly disclosed per-episode costs or pricing table at the time. The list of 12 tasks was updated on November 29, 2026.

## Tasks, layouts, and configuration

The environment seed was 0, with layouts 0–24 planned for each task. GPT-6 Astra planned through a native Codex session using high reasoning effort and a limit of 100 decisions. The VPP2 policy used the `joint2b_s100000` checkpoint. It predicted 32 steps per chunk and executed 24, using 10 Euler sampling steps, shift 1, and policy seed 1. SAM3 handled perception. The table gives each task’s native control-step limit.

| Task | Succeeded / Scored | Step limit |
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

For example, `sweep_blocks_random` succeeded on 1 of 16 scored layouts (6.25%). Evaluation paused after eight consecutive scored failures. The gap between planned and scored episodes includes layouts that never ran. The public CSV contains only the final scored episodes. Use the attempt logs to count interrupted attempts and retries.

Reference tools and prompts correspond to RPent commit `d59dbd2ba5ea2c440222ae200e5f451707e739cf`, with experience frozen from `RLinf/RPent-memory` at `4675606a62d57dd339d829d1a41d8c8b2f7e9d0a`. Each task reads global experience and available experience from the task family. The RoboUse-RSI main repository commit ID for this batch of episodes is not recorded.

## Recompute the results from episode records

[Download the CSV for all 246 scored episodes](results/robodojo-harness-vla.csv). Each row identifies an episode by `task, seed, layout`. The environment reports `success` as 0 or 1, and `steps` records the number of steps executed. Model-call and token counts come from the episode records. Total input tokens include cached input. Run the following command from the repository root using Python’s standard library.

```bash
python3 - <<'PY'
import csv
from collections import defaultdict
from statistics import mean

tasks = defaultdict(list)
with open("docs/evaluation/results/robodojo-harness-vla.csv") as f:
    for row in csv.DictReader(f):
        tasks[row["task"]].append(int(row["success"]))

for task, outcomes in tasks.items():
    print(f"{task:36} {sum(outcomes):2}/{len(outcomes):2}  {mean(outcomes):.2%}")
wins = sum(map(sum, tasks.values()))
scored = sum(map(len, tasks.values()))
print(f"Task average: {mean(map(mean, tasks.values())):.1%}")
print(f"Pooled episodes: {wins}/{scored} = {wins/scored:.1%}")
PY
```
