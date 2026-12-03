# RoboUse-RSI documentation

RoboUse-RSI connects methods, models, and simulators through a shared runner. Each episode records observations, calls, and task outcomes.

## Getting started

- [Quick start](quickstart.md) · Run RoboICL on the RoboDojo block-alignment task and inspect the result.
- [Environment setup](../environment/README.md) · Install the simulator for your benchmark and prepare policy weights and scene assets.

## Experiment examples

- [RoboDojo native tools](native-tool-setup.md) · Configure the tools available to the planner and start the simulator.
- [LIBERO-PRO policy evaluation](libero-pro.md) · Select task perturbations, set initial states, and configure the π₀.₅ policy.
- [HexaShell editions](hexashell-editions.md) · Select Preview, the pinned official standard runtime, or the shared adaptation.
- [Paired evaluation with frozen experience](paired-knowledge.md) · Run the same layout with and without experience collected during exploration.

## Evaluation results

The [benchmark results](benchmark-results.md) list the published task sets, success rates, and scoring conventions.

- [RoboDojo · Generalization Random](evaluation/robodojo.md) · Download the episode records and reproduce the per-task and overall success rates.
- [RoboCasa365 · Composite-Seen](evaluation/robocasa365.md) · Compare methods across 16 kitchen tasks.
- [Choose a configuration by benchmark](validated-configurations.md) · Find policy weights, planner backends, and simulator versions.

## User guides

- **Run experiments** · [Launch configuration](../robouse_rsi/recipes/launch/README.md) · [Cross-episode exploration and testing](research-workflows.md) · [Concurrent evaluation](inference-acceleration.md)
- **Inspect episodes** · [Trajectory viewer](../robouse_rsi/ui/README.md) · [Run directories](../robouse_rsi/runtime/NAMING.md) · [Recording format](../robouse_rsi/runtime/RECORDING.md)
- **Use training data** · [Dataset export](../robouse_rsi/runtime/DATASETS.md) · [Multimodal fine-tuning](finetuning.md)

## Developer reference

- [Code architecture](../robouse_rsi/README.md) · [Methods and components](../robouse_rsi/methods/README.md) · [Model adapters](../robouse_rsi/integrations/models/README.md) · [Benchmark adapters](../robouse_rsi/integrations/benchmarks/README.md)
- [Service configuration](../robouse_rsi/runtime/services/README.md) · [Command line](../robouse_rsi/cli/README.md) · [Contributing](../CONTRIBUTING.md) · [Third-party sources](provenance/README.md)
