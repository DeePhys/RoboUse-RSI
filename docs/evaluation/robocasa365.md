# RoboCasa365 · Composite-Seen

本页收录 16 个厨房任务。方法汇总沿用榜单公布值，逐任务表中的横线表示该方法未公布此项结果。公开记录只给出成功率，各项的成功数和实际计分回合数仍缺失。[榜单数据](../../website/static/benchmark-results.json)

## 方法汇总

| 方法 | 榜单成功率 | 有逐项公布值的任务 |
| --- | ---: | ---: |
| HexaShell | 85.0% | 16 / 16 |
| Spotter | 45.1% | 14 / 16 |
| PyRUA-Lean | 41.3% | 16 / 16 |
| HarnessVLA | 31.8% | 16 / 16 |

## 逐任务成功率

| 任务 | HexaShell | Spotter | PyRUA-Lean | HarnessVLA |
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

准备咖啡的[示例回合](../../website/static/ui/recordings/prepare_coffee/episode.json)记录了 HarnessVLA 的 OpenWAM 调用、925 个仿真步和成功判定。复现实验前请核对 365 版任务、资产与场景 split。[已验证的运行配置](../validated-configurations.md)
