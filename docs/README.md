# RoboUse-RSI documentation

RoboUse-RSI connects methods, models, and simulators through a shared runner. Each episode records observations, calls, and task outcomes.

## Getting started

- [Quick start](quickstart.md) · Install the controller, preview a command on CPU, then run a RoboDojo episode on a GPU and inspect the result.
- [Environment setup](../environment/README.md) · Install the simulator for your benchmark and prepare policy weights and scene assets.

## Run experiments

- [Choose a configuration by benchmark](experiments/configurations.md) · Find the simulator version, policy weights, and planner settings for a task set. [Launch configuration](../robouse_rsi/recipes/launch/README.md)
- [RoboDojo native tools](experiments/native-tool-setup.md) · Configure the tools available to the planner and start the simulator.
- [LIBERO-PRO policy evaluation](experiments/libero-pro.md) · Select task perturbations, set initial states, and configure the π₀.₅ policy.
- [Official LIBERO-10-Swap baselines](experiments/libero-reference-baselines.md) · Run pinned PyRUA-Lean and HexaShell standard, with an explicit Skills switch and resumable episode plans.
- [Cross-episode workflows](experiments/research-workflows.md) · Configure exploration and testing stages. To measure the effect of experience on the same layout, run the [paired experiment](experiments/paired-knowledge.md).
- [Concurrent evaluation](experiments/inference-acceleration.md) · Compare sequential episodes with concurrent episodes that share a policy service.
- [HexaShell editions](experiments/hexashell-editions.md) · Select Preview, the pinned official standard runtime, or the shared adaptation.

## Work with episode records

- [Inspect an episode](records/inspect-episodes.md) · Trace a failed decision or action and [locate the exported conversations and trajectories](records/inspect-episodes.md#export-conversations-and-trajectories).
- [Fine-tune on exported conversations](records/finetuning.md) · Use a ShareGPT export with LLaMA-Factory.

## Published evaluations

The [benchmark results](evaluation/README.md) explain how success rates are aggregated. Use the [RoboDojo episode records](evaluation/robodojo.md) to reproduce the reported rates, or compare methods across the [16 RoboCasa365 Composite-Seen tasks](evaluation/robocasa365.md).

The [LIBERO-10-Swap results](evaluation/libero-pro.md) separate HexaShell standard
with and without Skills and record their initial-state selections and budgets.

## Developer reference

- [Code architecture](../robouse_rsi/README.md) · [Methods and components](../robouse_rsi/methods/README.md) · [Model adapters](../robouse_rsi/integrations/models/README.md) · [Benchmark adapters](../robouse_rsi/integrations/benchmarks/README.md)
- [Service configuration](../robouse_rsi/runtime/services/README.md) · [Command line](../robouse_rsi/cli/README.md) · [Contributing](../CONTRIBUTING.md) · [Third-party sources](provenance/README.md)
