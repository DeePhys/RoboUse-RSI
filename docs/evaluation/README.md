# Published benchmark results

| Benchmark and task set | HarnessVLA mean per-task success rate | Published data |
| --- | ---: | --- |
| [RoboDojo · Generalization Random](robodojo.md) | 39.1% | 12 tasks and 246 scored episodes, with a per-episode CSV and a command to reproduce the results |
| [RoboCasa365 · Composite-Seen](robocasa365.md) | 31.8% | Per-task success rates for 16 tasks and a comparison across methods |

The mean per-task success rate gives each task equal weight. Pooling the episodes gives more weight to tasks with more scored episodes. For RoboDojo, the pooled rate is 116 successes in 246 episodes (47.2%).

For reproduction, look up the policy weights, planner backend, and environment version for each benchmark. The downloadable leaderboard also includes results for other methods. [Experiment configurations](../experiments/configurations.md) · [Leaderboard JSON](results/benchmark-results.json)

## Publishing new results

The [LIBERO-10-Swap evaluation](libero-pro.md) reports HexaShell standard + Skills
at 248/250 (99.2%) on states 20–44, alongside the earlier no-Skills and PyRUA-Lean
runs on states 0–24. The 100-episode official comparison subset is separate.

Report the task set and split, code and checkpoint revisions, planner and backend, seeds or layouts, and action and decision budgets. For each task, give the number of planned episodes, successes, scored episodes, and interrupted attempts. Include the result file and the command used to aggregate it. When reporting costs, give the model rates, pricing date, currency, and rate for cached input.
