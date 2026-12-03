<h1 align="center">RoboUse-RSI</h1>

<p align="center">
  <a href="docs/README.md"><img src="https://img.shields.io/badge/Documentation-8A2BE2?logo=readthedocs&amp;logoColor=white" alt="仓库文档"></a>
  <a href="https://deephys.github.io/RoboUse-RSI-Website/"><img src="https://img.shields.io/badge/Website-00ADEF?logo=data%3Aimage%2Fsvg%2Bxml%3Bbase64%2CPHN2ZyB4bWxucz0iaHR0cDovL3d3dy53My5vcmcvMjAwMC9zdmciIHZpZXdCb3g9IjAgMCAxNiAxNiIgZmlsbD0ibm9uZSIgc3Ryb2tlPSJ3aGl0ZSI%2BPGNpcmNsZSBjeD0iOCIgY3k9IjgiIHI9IjYuNSIvPjxlbGxpcHNlIGN4PSI4IiBjeT0iOCIgcng9IjMiIHJ5PSI2LjUiLz48cGF0aCBkPSJNMS41IDhoMTMiLz48L3N2Zz4%3D" alt="项目网站"></a>
  <a href="https://huggingface.co/spaces/deephys/RoboUse-RSI"><img src="https://img.shields.io/badge/Hugging_Face-yellow?logo=huggingface&amp;logoColor=white" alt="RoboUse-RSI Hugging Face Space"></a>
  <a href="https://modelscope.cn/datasets/DeePhys/RoboUse-RSI"><img src="https://img.shields.io/badge/ModelScope-4D6BFE?logo=modelscope&amp;logoColor=white" alt="ModelScope 魔搭数据集"></a>
  <img src="https://img.shields.io/badge/arXiv-Coming_Soon-lightgrey?labelColor=B31B1B&amp;logo=arxiv&amp;logoColor=white" alt="arXiv（即将发布）" title="arXiv（即将发布）">
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-Apache_2.0-blue" alt="Apache 2.0 许可证"></a>
</p>

<p align="center"><a href="README.md">English</a> · <a href="README.zh-CN.md">简体中文</a></p>

<h2 align="center">面向具身递归自我改进的可组合基础设施</h2>

RoboUse-RSI 是一个研究机器人智能体如何从交互经验中改进的开源框架。它将工作流编排与上下文、决策、执行和评估组件解耦。研究者可以沿用同一个工作流，只替换一个组件，在相同任务和预算下测量这项改动对成功率与成本的影响。

<p align="center"><img src="docs/assets/robouse-rsi-framework.webp" width="900" alt="RoboUse-RSI 工作流及其可替换组件"></p>

## 快速开始

在 Linux 上进入仓库根目录，用 Python 3.10 或更高版本安装控制器并预览第一个实验。这一步只需要 CPU。

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[runtime]'
python -m robouse_rsi methods list
python -m robouse_rsi launch --config robouse_rsi/recipes/launch/roboicl_quickstart.yaml --dry-run
```

预览会打印 RoboICL 的启动命令：任务为 `align_blocks`，seed 为 0，零示范，最多执行 10 个控制步。在配有 NVIDIA RTX GPU 的机器上，可继续安装 RoboDojo、准备场景并用内置 UI 查看回合。[运行第一个回合](docs/quickstart.md#run-your-first-episode)

## 最新动态

- **2026-12-02** · 参考方法和共享组件已分目录组织。可以从已有方法入手，修改提示词、记忆或执行策略。 [方法开发](robouse_rsi/methods/README.md)
- **2026-12-01** · 新增快速开始指南，演示如何用 RoboICL 运行 RoboDojo 的方块对齐任务。 [快速开始](docs/quickstart.md)
- **2026-11-29** · RoboDojo 榜单更新至 Generalization Random 的 12 项任务。HarnessVLA 共计分 246 个回合，按任务等权平均的成功率为 39.1%。 [逐任务成绩与回合 CSV](docs/evaluation/robodojo.md)

## 核心特性

- **可配置的工作流。** 可以在同一任务和模型下比较直接生成动作、执行控制代码或调用策略的效果。每个方法用 YAML 分别定义工作流、组件和运行后端。 [框架架构](robouse_rsi/README.md)
- **跨回合学习。** 智能体先探索并保存技能与经验，再在新的会话和布局上读取冻结快照，以相同布局上的空快照回合作为对照。 [配对实验](docs/experiments/paired-knowledge.md)
- **轨迹分析。** 回放一个回合，逐步查看规划器看到了什么、给策略下达了什么指令，以及机器人实际执行了哪些动作。结合任务评分、模型调用次数和 Token 用量，可以比较不同方法在同一任务上的成功率与成本。[轨迹查看器](robouse_rsi/ui/README.md)

## 方法与评测基准

<table>
  <thead>
    <tr>
      <th scope="col" width="50%">方法</th>
      <th scope="col" width="50%">评测基准</th>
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
          <li><a href="docs/experiments/libero-pro.md">LIBERO-PRO</a> ✅</li>
        </ul>
      </td>
    </tr>
  </tbody>
</table>

## 贡献指南

欢迎贡献新方法、基准适配器和可复现的评测。贡献方法时，可以从最接近的参考实现入手，并注明上游版本、运行依赖和评测设置。 [贡献指南](CONTRIBUTING.md)

## 引用与致谢

使用参考方法时，请引用其原始论文。各方法页列出了原作者的工作以及本项目移植的范围。感谢提供参考方法、仿真环境与策略模型的开发者。 [来源记录](docs/provenance/README.md)

RoboUse-RSI 自有代码使用 Apache 2.0 许可证。第三方组件遵循各自的许可条款。 [LICENSE](LICENSE) · [NOTICE](NOTICE) · [第三方许可](THIRD_PARTY_NOTICES.md)
