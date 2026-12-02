# RoboCasa365 · Composite-Seen

The leaderboard reports success rates for 16 kitchen tasks. A dash marks a task for which the method has no published result. The public records give percentages only, so the number of successes and scored episodes cannot be recovered from this table. [Leaderboard data](../../website/static/benchmark-results.json)

## Results by method

| Method | Published success rate | Tasks with published results |
| --- | ---: | ---: |
| HexaShell | 85.0% | 16 / 16 |
| Spotter | 45.1% | 14 / 16 |
| PyRUA-Lean | 41.3% | 16 / 16 |
| HarnessVLA | 31.8% | 16 / 16 |

## Per-task success rates

| Task | HexaShell | Spotter | PyRUA-Lean | HarnessVLA |
| --- | ---: | ---: | ---: | ---: |
| DeliverStraw | 93.3% | 16% | 0% | 20% |
| GetToastedBread | 83.3% | 0% | 38.5% | 0% |
| KettleBoiling | 93.3% | 24% | 53.8% | 36% |
| LoadDishwasher | 90% | 80% | 38.5% | 80% |
| PackIdenticalLunches | 43.3% | 32% | 8.3% | 28% |
| PreSoakPan | 100% | 76% | 69.2% | 64% |
| PrepareCoffee | 80% | — | 0% | 24% |
| RinseSinkBasin | 86.7% | 60% | 69.2% | 56% |
| ScrubCuttingBoard | 100% | 64% | 92.3% | 20% |
| SearingMeat | 93.3% | — | 8.3% | 0% |
| SetUpCuttingStation | 83.3% | 56% | 33.3% | 36% |
| StackBowlsCabinet | 93.3% | 56% | 83.3% | 52% |
| SteamInMicrowave | 56.7% | 64% | 33.3% | 36% |
| StirVegetables | 93.3% | 12% | 33.3% | 4% |
| StoreLeftoversInBowl | 83.3% | 32% | 33.3% | 8% |
| WashLettuce | 86.7% | 60% | 66.7% | 44% |

To view a complete execution, replay HarnessVLA's call to OpenWAM on seed 12, which completes the coffee preparation process in 925 steps. When reproducing the leaderboard, use the 365 version of the task, assets, and scenario split. [Coffee preparation episode](../../website/static/ui/recordings/prepare_coffee/episode.json) · [Experiment configuration](../validated-configurations.md#robocasa365)
