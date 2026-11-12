# 安装与兼容性

本目录维护共享 `.venv` 和存在原生依赖冲突的 benchmark 环境的安装、依赖清单、环境适配和安装验证。
模型与 benchmark 的加载接口在 [`integrations/models`](../openrsi/integrations/models/README.md) 和 [`integrations/benchmarks`](../openrsi/integrations/benchmarks/README.md)；
资源下载在 `openrsi/assets`，运行入口在 `openrsi/runtime`，记录分析在 `openrsi/evaluation/records`。

## 文件职责

| 文件 | 用途 |
| --- | --- |
| `install-unified.sh` | 创建 Python 3.12 控制器/模型环境，按依赖快照安装并运行测试及模型检查；不作为 RoboDojo 仿真环境 |
| `unified-requirements.in` | 直接依赖与本地源码包的输入清单 |
| `unified-overrides.txt` | 共享环境的版本覆盖约束 |
| `unified-resolved.txt` | 解析后的完整依赖快照，供安装脚本使用 |
| `install-robodojo.sh` | 创建 Python 3.11 / Sim 5.1 独立仿真环境，适用于刚体和布料任务 |
| `restore-benchmark-sources.py` | 只反向移除已知历史补丁，恢复固定版本的上游源码；冲突则停止 |
| `migrations/` | 已退役补丁的反向迁移依据；新安装不应用 |
| `llamafactory-requirements.in` / `llamafactory-resolved.txt` / `finetuning-sources.json` | 独立 LoRA 环境的依赖与源码/模型版本 |
| `check-finetuning.py` / `check-lora-adapter.py` | 用官方转换器检查截断，验证保存的 adapter 并重新加载推理；见 [微调实测](../docs/qwen3-vl-lora-smoke.md) |
| `setup-benchmarks.py` | 默认只校验源码；`--prepare` 初始化 RoboDojo 及嵌套子模块、移除旧补丁，然后校验上游原始源码 |
| `smoke-unified.py` | `models` 检查模型组件；`sim` 检查 RoboDojo 的基础物理与相机 |

三个依赖文件分别表示输入、覆盖约束和解析结果，不能互相替代。
更改依赖时应使用覆盖约束重新解析快照；安装使用 `--no-deps`，不要直接删减快照中的传递依赖。
RoboDojo 官方评测入口会导入其内置 XPolicyLab transport 定义；OpenRSI 适配器在构造时注入自己的客户端，运行时不调用 XPolicyLab 的策略部署入口。
版本覆盖可能与上游元数据声明不一致，安装成功不等于所有组合均兼容。

## 使用

在项目根目录执行：

```bash
# 控制器和模型依赖；不启动 RoboDojo 仿真
bash environment/install-unified.sh
bash environment/install-robodojo.sh

# 新安装或从旧版升级：准备固定版本源码，移除旧版遗留补丁
python3 environment/setup-benchmarks.py --prepare

# 只读校验现有 benchmark 源码
.venv/bin/python environment/setup-benchmarks.py

# 按需单独检查（使用 GPU）
.venv/bin/python environment/smoke-unified.py models
.venvs/robodojo/bin/python environment/smoke-unified.py sim
```

模型检查使用随机初始化的小模型和 OpenWAM 注意力组件，不加载训练权重。
仿真检查验证基础场景的 reset、step、render 和 RGB 相机，不运行完整任务或计算 benchmark 分数。
当前固定版本的 RoboDojo 使用 Python 3.11 / Isaac Sim 5.1，刚体和布料任务采用同一版本组合。Sim 6 暂不支持：启动前会报告版本不匹配及安装命令，不修改 IsaacLab 或 RoboDojo 源码来绕过它。

控制器使用 `.venv`；仿真默认选择 `.venvs/robodojo`，也可复用已有 `.venvs/robodojo-cloth`。第三方使用固定版本的 RoboDojo 及其嵌套 IsaacLab/cuRobo 原始源码。
共享依赖快照仍包含历史 Sim 6 包，保留用于恢复模型环境；安装这些包不代表支持用它运行 RoboDojo。
完整任务所需资源与模型权重须另行准备，数据目录可通过 `OPENRSI_DATA_ROOT` 指定。

## 第三方源码与 OpenRSI 的边界

RoboDojo 保留任务场景、机器人模型、原生插值/IK 和官方评分。OpenRSI 的客户端注入、资源/结果路径、动作连续性检查、相机就绪检查及失败记录分别位于 `integrations/benchmarks` 和 `runtime`，第三方代码不导入 OpenRSI。

RoboDojo 的原生工厂没有客户端注入参数，因此适配器在受锁保护的构造期间临时替换客户端绑定，完成或报错后立即恢复；控制和观测扩展只绑定当前实例。资产配置和仿真依然使用独立进程，不支持在同一进程并发创建不同资源根目录的环境。

安装脚本先执行 `setup-benchmarks.py --prepare`。四个历史补丁（包括 Sim 6 兼容补丁）仅用于反向迁移，之后 RoboDojo 和 IsaacLab 子模块应保持干净。若第三方文件有其他冲突改动，准备脚本会报错并保留文件，不执行强制重置。

环境适配信息保存在 `openrsi/config/benchmark-runtimes.json`，启动前由 `benchmark_runtime.py` 检查 Python 和仿真版本。ICL 解释器优先级为显式 `--sim-python` → `ROBODOJO_PYTHON` → `OPENRSI_SIM_PYTHON` → 已安装的隔离环境。直接运行 `serve robodojo` 时需用对应解释器启动；设置环境变量不会替换已经启动的 Python 进程。

用户可以提供自己的兼容环境，不必按固定目录安装：

```bash
export OPENRSI_SIM_PYTHON=/absolute/path/to/sim51/bin/python
# 或指定安装位置，安装后将上述变量指向它
OPENRSI_ROBODOJO_VENV=/absolute/path/to/sim51 bash environment/install-robodojo.sh
```

新增版本支持应在 OpenRSI 适配层及环境配置中实现，并验证原生控制和评分语义。仅修改版本声明不能使不兼容的物理 API 恢复可用。

## RoboDojo 布料环境

`fold_clothes` 使用 `.venvs/robodojo-cloth`（Python 3.11 / Isaac Sim 5.1），与共享 `.venv`、Pi0.5 模型环境相互独立。已验证衣物场景初始化和三路 RGB 采集，并完成直控与 Pi0.5 监督各一条 200 步短轨迹，得分分别为 0 和 20/100，均未完成任务；见[实测报告](../docs/fold-clothes-validation-2026-11-02.md)。

```bash
bash environment/install-robodojo-cloth.sh

# 直控入口显式选择仿真解释器；模型调用仍使用共享环境
.venv/bin/python -m openrsi icl fold_clothes --shots 0 --provider codex \
  --sim-python .venvs/robodojo-cloth/bin/python --policy-python .venv/bin/python \
  --reasoning-effort xhigh --action-horizon 10 --seed 0 --layout 0 --dry-run
```

监督运行使用 `.venvs/robodojo-cloth/bin/python -m openrsi serve robodojo`，参数见[监督指南](../openrsi/orchestration/supervision/NATIVE.md)，任务改为 `fold_clothes`。策略服务继续使用 `.venvs/pi05`。运行仿真前需接受 NVIDIA 许可；`--dry-run` 不启动仿真。

`robodojo-cloth-requirements.in`、`robodojo-cloth-overrides.txt`、`robodojo-cloth-resolved.txt` 分别保存输入、版本覆盖和依赖快照。IsaacLab 的较新 Starlette 固定版本与 Sim 5.1 自带 FastAPI 冲突，本环境保留 Sim 5.1 兼容版本，不验证直播服务。安装脚本通过 NVIDIA 官方源直连下载，并复用本机缓存。

版本要求见 [NVIDIA 5.1 安装说明](https://docs.isaacsim.omniverse.nvidia.com/5.1.0/installation/install_python.html)；该版的 [Prims API 文档](https://docs.isaacsim.omniverse.nvidia.com/5.1.0/py/source/extensions/isaacsim.core.prims/docs/index.html) 仍包含 `SingleClothPrim`。

## 历史记录

旧安装笔记、RoboICL 试跑笔记及三份验证输出已原样归档至
本机 `runs/environment-history/2026-10-30/`，
附原路径与 SHA256 清单。它们属于历史记录，旧入口和命令可能已失效。
归档位于 Git 忽略的 `runs/`，仅保存在本机。这些记录不代表后续代码重构已重新完成 GPU 验证。


## RoboTwin / RoboCasa 兼容环境

RoboDojo 刚体和布料任务均使用上面的独立 Sim 5.1 环境。RoboTwin 的 NumPy 1.x 原生扩展，以及当前模型接口对应的
RoboCasa v0.2 依赖，与共享 Python 3.12 / NumPy 2.3 环境不兼容，因此放在
`.venvs/robotwin` 和 `.venvs/robocasa`（Python 3.10）。这些是 benchmark 环境，不绑定某种 ICL 方法。

- `robotwin-requirements.in`、`robocasa-requirements.in`：各自安装输入。
- `robotwin-resolved.txt`、`robocasa-resolved.txt`：通过依赖检查的完整版本快照，安装脚本优先使用；OpenRSI 与 cuRobo 分阶段安装。
- `apply-robotwin-compat.py`：应用 RoboTwin 官方要求的 MPLib 调整，不修改共享下载缓存。
- `benchmark-sources.json`：RoboTwin、RoboCasa、robosuite 和 RoboTwin cuRobo 的源码版本。
- `install-benchmark.sh`：在已准备源码和编译工具的情况下，安装或恢复单个 benchmark 环境。
- `.tools/cuda-12.1`：本机 RoboTwin cuRobo 的编译工具；不替换系统 CUDA。

```bash
bash environment/install-benchmark.sh robotwin
bash environment/install-benchmark.sh robocasa

# 创建场景、reset、读取 RGB，并执行 3 个保持动作；不调用策略模型
.venv/bin/python -m openrsi.cli.main benchmark robotwin --smoke-test --output runs/smoke/robotwin
.venv/bin/python -m openrsi.cli.main benchmark robocasa --smoke-test --output runs/smoke/robocasa
```

`runtime/launch/benchmark.py` 优先使用 `<BENCHMARK>_PYTHON`，其次 `OPENRSI_PYTHON`，然后选择已安装的
`.venvs/<benchmark>/bin/python`；不存在时回退共享 `.venv`。
直接在 Python 中调用 `load_benchmark` 时，须使用相应兼容解释器。

本机资源安装和验证记录位于 `runs/benchmark-install/2026-10-30/`。
RoboTwin 验证选择官方 `handover_block`（无需随机纹理库），RoboCasa 选择 `OpenSingleDoor`。
这些检查不代表全部任务、策略效果或完整 benchmark 分数。

RoboCasa v0.2 必须使用对应旧版资产；2026-10-30 安装时检查到的 Hugging Face `robocasa/robocasa-assets` 快照中，
Objaverse XML 已改为新版结构，不能直接混用。本机从固定版本
`Tej3/robocasa-v02-kitchen-assets@6710dc77871f283c94a06cf097be157c41bfe3e3`
恢复旧版文件，镜像清单标注来源为 v0.2 官方 Box 下载地址。逐文件核对 ZIP CRC32，
本地 SHA256 清单位于 `data/robocasa/downloads/v02-*-installed.json`；只下载差异，
没有把远程 ZIP 的公布 SHA256 当作本机已完成的整包校验。

## 原生工具会话与参考模型

指定 RoboDojo Pi0.5 `59999`、SAM3、RLinf/OpenPI 和持久 Codex SDK 会话使用独立环境，见 [安装与运行](../docs/native-tool-setup.md)。模型下载默认不使用环境代理，固定来源见 `model-sources.json`，权重清单位于 `openrsi/config/assets/robodojo_pi05_sam3.json`。

## LIBERO-PRO 参考环境

使用独立 `.venvs/libero-pro`（Python 3.11 / MuJoCo 3.3.0 / robosuite 1.5.2）和 `.venvs/libero-policy`，源码固定版本见 [清单](libero-reference-sources.json)。官方 Pi0.5 已在沙拉酱入篮任务跑通完整轨迹。[安装命令与验证记录](../docs/libero-pro-validation-20261102.md)。不要用该环境替换现有 RoboDojo 或 RoboCasa 环境。

## 训练数据写入环境

LeRobot 的数据写入依赖与仿真及 policy 分开，使用 `.venvs/datasets` 或 `OPENRSI_DATASET_PYTHON` 指定解释器。依赖固定在 [datasets-requirements.in](datasets-requirements.in)，准备方式及验证规则见 [训练数据](../openrsi/runtime/DATASETS.md)。不需要在每个 Isaac Sim 环境安装 LeRobot。
