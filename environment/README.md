# 安装与兼容性

本目录维护共享 `.venv` 和存在原生依赖冲突的 benchmark 环境的安装、依赖清单、兼容补丁和安装验证。
模型与 benchmark 的加载接口在 `openrsi/robot` 和 `openrsi/benchmark`；
资源下载在 `openrsi/assets`，运行入口在 `openrsi/runtime`，记录分析在 `openrsi/analysis`。

## 文件职责

| 文件 | 用途 |
| --- | --- |
| `install-unified.sh` | 创建 Python 3.12 `.venv`，按依赖快照安装，应用补丁，运行项目测试及模型/仿真冒烟检查 |
| `unified-requirements.in` | 直接依赖与本地源码包的输入清单 |
| `unified-overrides.txt` | 共享环境的版本覆盖约束 |
| `unified-resolved.txt` | 解析后的完整依赖快照，供安装脚本使用 |
| `apply-compat.py` | 按顺序应用补丁；已应用则跳过，冲突则报错 |
| `patches/` | Isaac Sim 6 兼容、挂起对话框设置和 RoboDojo 的 OpenRSI 接口补丁 |
| `setup-benchmarks.py` | 只校验共享 benchmark 源码与锁文件，不下载或创建 checkout |
| `smoke-unified.py` | `models` 检查模型组件；`sim` 检查 RoboDojo 的基础物理与相机 |

三个依赖文件分别表示输入、覆盖约束和解析结果，不能互相替代。
更改依赖时应使用覆盖约束重新解析快照；安装使用 `--no-deps`，不要直接删减快照中的传递依赖。
当前快照仍包含早期安装的 XPolicyLab 包；OpenRSI 运行接口不依赖它。
版本覆盖可能与上游元数据声明不一致，安装成功不等于所有组合均兼容。

## 使用

在项目根目录执行：

```bash
# 完整安装和验证；包含 GPU 模型组件与 Isaac Sim 启动
bash environment/install-unified.sh

# 只读校验现有 benchmark 源码
.venv/bin/python environment/setup-benchmarks.py

# 按需单独检查（使用 GPU）
.venv/bin/python environment/smoke-unified.py models
.venv/bin/python environment/smoke-unified.py sim
```

模型检查使用随机初始化的小模型和 OpenWAM 注意力组件，不加载训练权重。
仿真检查验证基础场景的 reset、step、render 和 RGB 相机，不运行完整任务或计算 benchmark 分数。
当前 Sim 6 补丁以刚体任务为目标，旧软体/布料接口仍需进一步适配。

默认使用项目 `.venv` 和 `third_party/RoboDojo` 及其嵌套 IsaacLab/cuRobo 源码。
完整任务所需资源与模型权重须另行准备，数据目录可通过 `OPENRSI_DATA_ROOT` 指定。

## 历史记录

旧安装笔记、RoboICL 试跑笔记及三份验证输出已原样归档至
[`runs/environment-history/2026-10-30/`](../runs/environment-history/2026-10-30/README.md)，
附原路径与 SHA256 清单。它们属于历史记录，旧入口和命令可能已失效。
归档位于 Git 忽略的 `runs/`，仅保存在本机。本次目录清理没有重新安装依赖或运行 GPU 验证。


## RoboTwin / RoboCasa 兼容环境

RoboDojo 仍使用共享 `.venv`。RoboTwin 的 NumPy 1.x 原生扩展，以及当前模型接口对应的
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

`benchmark.main` 优先使用 `<BENCHMARK>_PYTHON`，其次 `OPENRSI_PYTHON`，然后选择已安装的
`.venvs/<benchmark>/bin/python`；不存在时回退共享 `.venv`。
直接在 Python 中调用 `load_benchmark` 时，须使用相应兼容解释器。

本机资源安装和验证记录位于 `runs/benchmark-install/2026-10-30/`。
RoboTwin 验证选择官方 `handover_block`（无需随机纹理库），RoboCasa 选择 `OpenSingleDoor`。
这些检查不代表全部任务、策略效果或完整 benchmark 分数。

RoboCasa v0.2 必须使用对应旧版资产；官方 Hugging Face `robocasa/robocasa-assets` 当前快照的
Objaverse XML 已改为新版结构，不能直接混用。本机从固定版本
`Tej3/robocasa-v02-kitchen-assets@6710dc77871f283c94a06cf097be157c41bfe3e3`
恢复旧版文件，镜像清单标注来源为 v0.2 官方 Box 下载地址。逐文件核对 ZIP CRC32，
本地 SHA256 清单位于 `data/robocasa/downloads/v02-*-installed.json`；只下载差异，
没有把远程 ZIP 的公布 SHA256 当作本机已完成的整包校验。
