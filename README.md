<h1 align="center"><img src="docs/assets/robouse-rsi-logo.png" width="460" alt="RoboUse-RSI"></h1>

<p align="center">
  <a href="docs/README.md"><img src="https://img.shields.io/badge/Documentation-8A2BE2?logo=readthedocs&amp;logoColor=white" alt="Documentation"></a>
  <a href="https://deephys.github.io/RoboUse-RSI-Website/"><img src="https://img.shields.io/badge/Website-00ADEF?logo=data%3Aimage%2Fsvg%2Bxml%3Bbase64%2CPHN2ZyB4bWxucz0iaHR0cDovL3d3dy53My5vcmcvMjAwMC9zdmciIHZpZXdCb3g9IjAgMCAxNiAxNiIgZmlsbD0ibm9uZSIgc3Ryb2tlPSJ3aGl0ZSI%2BPGNpcmNsZSBjeD0iOCIgY3k9IjgiIHI9IjYuNSIvPjxlbGxpcHNlIGN4PSI4IiBjeT0iOCIgcng9IjMiIHJ5PSI2LjUiLz48cGF0aCBkPSJNMS41IDhoMTMiLz48L3N2Zz4%3D" alt="Project website"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-Apache_2.0-blue" alt="Apache 2.0 license"></a>
  <br>
  <a href="https://huggingface.co/spaces/deephys/RoboUse-RSI"><img src="https://img.shields.io/badge/Hugging_Face-Coming_Soon-lightgrey?labelColor=yellow&amp;logo=huggingface&amp;logoColor=white" alt="RoboUse-RSI Hugging Face Space"></a>
  <a href="https://modelscope.cn/datasets/DeePhys/RoboUse-RSI"><img src="https://img.shields.io/badge/ModelScope-Coming_Soon-lightgrey?labelColor=4D6BFE&amp;logo=modelscope&amp;logoColor=white" alt="ModelScope dataset"></a>
  <img src="https://img.shields.io/badge/arXiv-Coming_Soon-lightgrey?labelColor=B31B1B&amp;logo=arxiv&amp;logoColor=white" alt="arXiv (Coming Soon)" title="arXiv (Coming Soon)">
</p>

<p align="center"><a href="README.md">English</a> · <a href="README.zh-CN.md">简体中文</a></p>

<h2 align="center">Composable Infrastructure for Embodied Recursive Self-Improvement</h2>

<p align="center">Zixuan Xiong, Ziteng Gao, Xiangcheng Zhan, Weisheng Dai, Feiyang Hong, Jiangbo Pei, Shuo Yang<sup>✉</sup><br>
Harbin Institute of Technology, Shenzhen</p>

We introduce **RoboUse-RSI**, an open-source and composable infrastructure for embodied RSI. RoboUse-RSI provides a configurable **harness** that integrates the **robot-use agent** with four components: **context**, **execution**, **evaluation**, and **learning**. This architecture enables reusable component development and controlled comparisons under matched resource budgets. RoboUse-RSI currently supports 8 embodied RSI methods and 5 robotics benchmarks.

<p align="center"><img src="docs/assets/robouse-rsi-framework.webp" width="900" alt="RoboUse-RSI workflows and their interchangeable components"></p>

## Quick Start

From a Linux checkout, install the controller and preview the first experiment. This step runs on CPU and requires Python 3.10+.

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[runtime]'
python -m robouse_rsi methods list
python -m robouse_rsi launch --config robouse_rsi/recipes/launch/roboicl_quickstart.yaml --dry-run
```

The preview prints a zero-shot RoboICL command for `align_blocks`, seed 0, with a 10-step budget. To run it on an NVIDIA RTX machine, install RoboDojo, prepare the scene, and open the built-in viewer. [Run your first episode](docs/quickstart.md#run-your-first-episode)

## What's New

- **2026-12-02** · Reference methods and shared components now live in separate packages. Start from an existing method to change its prompts, memory, or execution policy. [Method development](robouse_rsi/methods/README.md)
- **2026-12-01** · Added a quick start for running RoboICL on RoboDojo’s block-alignment task. [Quick start](docs/quickstart.md)

## Key Features

- **Configurable workflows.** Use the same task and model to compare direct action generation, control code, or calls to a learned policy. Each method declares its workflow, components, and runtime in YAML. [Architecture](robouse_rsi/README.md)
- **Learning across episodes.** Let an agent explore, freeze its skills and lessons, then test them in a fresh session on a held-out layout. An empty snapshot provides the paired control. [Paired experiment](docs/experiments/paired-knowledge.md)
- **Trajectory analysis.** Replay an episode to see what the planner observed, what it asked the policy to do, and how the robot moved. Use task scores, model calls, and token usage to compare the success and cost of different methods on the same task. [Trajectory viewer](robouse_rsi/ui/README.md)

## Methods and benchmarks

<table>
  <thead>
    <tr>
      <th scope="col" width="300">Methods</th>
      <th scope="col" width="300">Benchmarks</th>
    </tr>
  </thead>
  <tbody>
    <tr>
      <td valign="top">
        <ul>
          <li><a href="robouse_rsi/methods/robo_probe/README.md">RoboProbe</a>&nbsp;✅</li>
          <li><a href="robouse_rsi/methods/robo_icl/README.md">RoboICL</a>&nbsp;✅</li>
          <li><a href="robouse_rsi/methods/pyrua_lean/README.md">PyRUA-&#8288;Lean</a>&nbsp;✅</li>
          <li><a href="robouse_rsi/methods/hexa_shell/README.md">HexaShell</a>&nbsp;✅</li>
          <li><a href="robouse_rsi/methods/harness_vla/README.md">HarnessVLA</a>&nbsp;✅</li>
          <li><a href="robouse_rsi/methods/emerge_policy/README.md">EMERGE-&#8288;Policy</a>&nbsp;✅</li>
          <li><a href="robouse_rsi/methods/spotter/README.md">Spotter</a>&nbsp;✅</li>
          <li><a href="robouse_rsi/methods/embodied_evo/README.md">EmbodiedEVO</a>&nbsp;✅</li>
        </ul>
      </td>
      <td valign="top">
        <ul>
          <li><a href="docs/experiments/configurations.md#robodojo">RoboDojo</a>&nbsp;✅</li>
          <li><a href="docs/experiments/configurations.md#robocasa365">RoboCasa365</a>&nbsp;✅</li>
          <li><a href="environment/README.md">RoboTwin&nbsp;2.0</a>&nbsp;✅</li>
          <li><a href="robouse_rsi/integrations/benchmarks/README.md">LIBERO</a>&nbsp;✅</li>
          <li><a href="docs/experiments/libero-pro.md">LIBERO-&#8288;PRO</a>&nbsp;✅</li>
        </ul>
      </td>
    </tr>
  </tbody>
</table>

## Contributing

New methods, benchmark adapters, and reproducible evaluations are welcome. To contribute a method, start from the closest reference implementation and document the upstream revision, dependencies, and evaluation settings. [Contribution guide](CONTRIBUTING.md)

## Citation and Acknowledgments

If you use RoboUse-RSI in your research, please cite our work.

```bibtex
@misc{robouse_rsi_2026,
  author = {Zixuan Xiong and Ziteng Gao and Xiangcheng Zhan and Weisheng Dai and
            Feiyang Hong and Jiangbo Pei and Shuo Yang},
  title  = {{RoboUse-RSI}: Composable Infrastructure for Embodied Recursive Self-Improvement},
  year   = {2026},
  url    = {https://github.com/DeePhys/RoboUse-RSI}
}
```

When using a reference method, cite its original paper. Each method page links to its authors’ work and describes what was ported. We thank the developers of the methods, simulators, and policies on which these experiments depend. [Upstream sources](docs/provenance/README.md)

RoboUse-RSI’s own code is licensed under Apache 2.0. Third-party components retain their respective licenses. [LICENSE](LICENSE) · [NOTICE](NOTICE) · [Third-party notices](THIRD_PARTY_NOTICES.md)
