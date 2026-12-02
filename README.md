<h1 align="center">RoboUse-RSI</h1>

<p align="center">
  <a href="docs/README.md"><img src="https://img.shields.io/badge/Documentation-8A2BE2?logo=readthedocs&amp;logoColor=white" alt="Documentation"></a>
  <a><img src="https://img.shields.io/badge/Hugging_Face-yellow?logo=huggingface&amp;logoColor=white" alt="Hugging Face (not yet available)" title="Hugging Face (not yet available)"></a>
  <a><img src="https://img.shields.io/badge/ModelScope-4D6BFE" alt="ModelScope (not yet available)" title="ModelScope (not yet available)"></a>
  <a><img src="https://img.shields.io/badge/arXiv-Coming_Soon-lightgrey?labelColor=B31B1B&amp;logo=arxiv&amp;logoColor=white" alt="arXiv (Coming Soon)" title="arXiv (Coming Soon)"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-Apache_2.0-blue" alt="Apache 2.0 license"></a>
</p>

<p align="center"><a href="README.md">English</a> · <a href="README.zh-CN.md">简体中文</a></p>

<h2 align="center">Composable Infrastructure for Embodied Recursive Self-Improvement</h2>

RoboUse-RSI is an open-source framework for studying how robot agents improve through experience. It separates workflow orchestration from the components that supply context, choose actions, execute them, and evaluate outcomes. Researchers can reuse a workflow, change one component, and measure how that change affects task success and cost under the same budget.

<p align="center"><img src="website/static/assets/robouse-rsi-framework.webp" width="900" alt="RoboUse-RSI workflows and their interchangeable components"></p>

## Quick Start

Run a zero-shot RoboICL episode on RoboDojo’s block-alignment task. From the repository root, use a Linux machine with an Isaac Sim 5.1-compatible NVIDIA RTX GPU, Python 3.10+, uv, and a signed-in Codex CLI. Follow the setup guide for the simulator license and asset requirements. [Setup guide](docs/quickstart.md#run-your-first-episode)

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[runtime]'
bash environment/install.sh --env robodojo
python -m robouse_rsi assets robodojo --task align_blocks
python -m robouse_rsi launch --config robouse_rsi/recipes/launch/roboicl_quickstart.yaml
python -m robouse_rsi ui ./runs/quickstart
```

The recipe runs up to 10 control steps. Open `http://127.0.0.1:8765` to inspect the observations, actions, and native task score. To explore a recorded episode with Python alone, follow the [replay walkthrough](docs/quickstart.md#replay-a-recorded-episode).

## What's New

- **2026-12-02** · Reference methods and shared components now live in separate packages. Start from an existing method to change its prompts, memory, or execution policy. [Method development](robouse_rsi/methods/README.md)
- **2026-12-01** · The first-run guide pairs a recorded scissors-pickup episode with a live RoboICL example. [Walkthrough](docs/quickstart.md)
- **2026-11-29** · The RoboDojo results cover 12 Generalization Random tasks. HarnessVLA reached 39.1% task-averaged success across 246 scored episodes. [Results and episode CSV](docs/evaluation/robodojo.md)

## Key Features

- **Configurable workflows.** Use the same task and model to compare direct action generation, control code, or calls to a learned policy. Each method declares its workflow, components, and runtime in YAML. [Architecture](robouse_rsi/README.md)
- **Learning across episodes.** Let an agent explore, freeze its skills and lessons, then test them in a fresh session on a held-out layout. An empty snapshot provides the paired control. [Paired experiment](docs/paired-knowledge.md)
- **Trajectory analysis.** Replay an episode to see what the planner observed, what it asked the policy to do, and how the robot moved. Use task scores, model calls, and token usage to compare the success and cost of different methods on the same task. [Trajectory viewer](robouse_rsi/ui/README.md)

## Methods and benchmarks

<table>
  <thead>
    <tr>
      <th scope="col" width="50%">Methods</th>
      <th scope="col" width="50%">Benchmarks</th>
    </tr>
  </thead>
  <tbody>
    <tr>
      <td valign="top">
        <ul>
          <li><a href="robouse_rsi/methods/robo_probe/README.md">RoboProbe</a> ✅</li>
          <li><a href="robouse_rsi/methods/robo_icl/README.md">RoboICL</a> ✅</li>
          <li><a href="robouse_rsi/methods/pyrua_lean/README.md">PyRUA-Lean</a> ✅</li>
          <li><a href="robouse_rsi/methods/hexa_shell/README.md">HexaShell</a> ✅</li>
          <li><a href="robouse_rsi/methods/harness_vla/README.md">HarnessVLA</a> ✅</li>
          <li><a href="robouse_rsi/methods/emerge_policy/README.md">EMERGE-Policy</a> ✅</li>
          <li><a href="robouse_rsi/methods/spotter/README.md">Spotter</a> ✅</li>
          <li><a href="robouse_rsi/methods/embodied_evo/README.md">EmbodiedEVO</a> ✅</li>
        </ul>
      </td>
      <td valign="top">
        <ul>
          <li><a href="docs/evaluation/robodojo.md">RoboDojo</a> ✅</li>
          <li><a href="docs/evaluation/robocasa365.md">RoboCasa365</a> ✅</li>
          <li><a href="environment/README.md">RoboTwin 2.0</a> ✅</li>
          <li><a href="robouse_rsi/integrations/benchmarks/README.md">LIBERO</a> ✅</li>
          <li><a href="docs/libero-pro.md">LIBERO-PRO</a> ✅</li>
        </ul>
      </td>
    </tr>
  </tbody>
</table>

## Contributing

New methods, benchmark adapters, and reproducible evaluations are welcome. To contribute a method, start from the closest reference implementation and document the upstream revision, dependencies, and evaluation settings. [Contribution guide](CONTRIBUTING.md)

## Citation and Acknowledgments

When using a reference method, cite its original paper. Each method page links to its authors’ work and describes what was ported. We thank the developers of the methods, simulators, and policies on which these experiments depend. [Upstream sources](docs/provenance/README.md)

RoboUse-RSI’s own code is licensed under Apache 2.0. Third-party components retain their respective licenses. [LICENSE](LICENSE) · [NOTICE](NOTICE) · [Third-party notices](THIRD_PARTY_NOTICES.md)
