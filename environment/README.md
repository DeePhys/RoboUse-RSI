# 环境安装

从仓库根目录执行下列命令。回放随库实验只需 Python 3，启动命令见[快速开始](../docs/quickstart.md#回放一次实验)。运行机器人任务时，按所选策略和仿真器准备对应环境。

首次搭建时，先按快速开始安装基础 Python 包，再选择实验需要的组件。例如：

```bash
bash environment/install.sh --env robodojo
bash environment/install.sh --env robocasa --policy openwam
```

可选基准为 `robodojo`、`robotwin`、`robocasa` 和 `libero-pro`。单独安装策略可运行 `bash environment/install.sh --policy openwam`，默认服务解释器为 `.venvs/openwam/bin/python`。安装使用上游推荐的 CUDA 12.8 PyTorch 轮子，需要兼容的 NVIDIA 驱动和 C 编译器。已有可运行 RoboUse-RSI 服务的 OpenWAM 环境可加 `--openwam-python /path/to/bin/python` 校验并复用，在实验配置中将策略服务解释器设为同一路径。按需在模型配置中用 `openwam_root` 指定包含 `configs/deploy.yaml` 的源码目录。基准和策略分别安装，运行时还需选用与该基准动作空间匹配的适配器和权重。

只准备源码可加 `--sources-only`。安装器按清单中的 commit 获取源码，优先复用 `third_party/` 下的同版本 checkout（包括指向已有 checkout 的目录软链接）。遇到版本不符会报告差异并保留原目录。RoboDojo 的嵌套依赖按上游固定版本初始化。以下是各组件的安装入口。

| 用途 | 安装入口 | 默认环境 |
| --- | --- | --- |
| 控制器与 Pi0.5、OpenWAM 模型组件 | `bash environment/install-unified.sh` | `.venv`，Python 3.12 |
| RoboDojo 刚体与布料仿真 | `bash environment/install.sh --env robodojo` | `.venvs/robodojo`，Python 3.11 / Isaac Sim 5.1 |
| RoboTwin 仿真 | `bash environment/install.sh --env robotwin` | `.venvs/robotwin`，Python 3.10，编译 cuRobo 需要 CUDA 12.1 的 nvcc |
| RoboCasa v0.2 仿真 | `bash environment/install.sh --env robocasa` | `.venvs/robocasa`，Python 3.10，需配套 v0.2 资产 |
| LIBERO-PRO 仿真与参考策略 | [安装与启动](../docs/libero-pro.md) | `.venvs/libero-pro` 与 `.venvs/libero-policy` |
| 独立 Pi0.5 策略服务 | `bash environment/install-pi05.sh` | `.venvs/pi05`，复用已安装的控制器环境，需先准备 FlashVLA 源码 |
| RoboScope 推理通信 | `bash environment/setup-roboscope.sh <虚拟环境的 Python 路径>` | 安装到已有的虚拟环境，默认使用 `.venv` |

模型权重和任务资产单独准备，可通过 `ROBOUSE_RSI_ASSETS` 指定资产根目录。模型服务配置见[原生工具与策略服务](../docs/native-tool-setup.md)。

## 检查 RoboDojo 安装

以下命令分别检查固定版本源码、模型组件和仿真相机。后两项需要对应环境和 GPU。

```bash
python3 environment/setup-benchmarks.py
.venv/bin/python environment/controller/smoke-unified.py models
.venvs/robodojo/bin/python environment/controller/smoke-unified.py sim
```

模型检查使用小型随机初始化模型和 OpenWAM 组件。仿真检查覆盖 reset、step、render 和 RGB 相机。运行完整任务还需准备场景资产并接受 NVIDIA 许可。

控制器和仿真器各用自己的解释器。已有兼容的仿真环境可通过 `--sim-python` 或 `ROBOUSE_RSI_SIM_PYTHON` 指定。布料专用安装入口 `install-robodojo-cloth.sh` 默认写入 `.venvs/robodojo-cloth`，已有标准 RoboDojo 环境也可运行布料任务。

## 目录索引

| 目录 | 内容 |
| --- | --- |
| [controller/](controller/) | 共享控制器依赖、原生规划器依赖及模型和仿真检查脚本 |
| [benchmarks/](benchmarks/) | 各仿真器的依赖、版本快照和 RoboTwin 兼容脚本 |
| [policies/](policies/) | Pi0.5、LIBERO 和其他参考策略服务的依赖 |
| [training/](training/) | [训练数据写入](../robouse_rsi/runtime/DATASETS.md)、[LoRA 微调与验证](../docs/finetuning.md)所需的依赖和检查脚本 |
| [sources/](sources/) | 模型、基准和微调框架的上游来源及固定版本 |
| [migrations/](migrations/) | 旧版 RoboDojo 和 IsaacLab 补丁与恢复工具 |

仿真器的解释器和软件版本在 [benchmark-runtimes.json](benchmarks/benchmark-runtimes.json) 中设置，上游源码校验使用 [benchmark-dependencies.json](sources/benchmark-dependencies.json)。监督启动脚本从本机的 `environment/env.sh` 加载服务环境变量，该文件由使用者维护并排除在版本控制和分发包之外。

维护依赖时，修改对应的 `*-requirements.in`。提供 `*-overrides.txt` 的环境应带上该约束重新生成 `*-resolved.txt`，安装脚本使用解析后的快照恢复环境。

首次准备 RoboDojo 源码或升级旧 checkout 时，运行 `python3 environment/setup-benchmarks.py --prepare`。它会获取固定版本的 RoboDojo 源码和嵌套依赖、反向移除已知历史补丁，遇到冲突时停止。省略 `--prepare` 即可只读检查。
