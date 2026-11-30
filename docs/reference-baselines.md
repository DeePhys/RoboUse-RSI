# 已测 PyRUA-Lean / HexaShell 的复现入口

复现包单独分发。将 `ROBOUSE_RSI_ASSETS` 指向包含 `robouse_rsi/reproduction/data/manifest.json` 的外部目录。

`python -m robouse_rsi reproduce` 启动产生既有基线实验的原版接入代码。该入口固定
RoboUse-RSI 执行代码、上游版本、兼容补丁和实验配置，在独立进程中运行。
`methods run pyrua_lean`、`methods run hexa_shell` 仍使用合并版的公共组件实现。
报告实验时应注明所选入口和源码清单，不能将两个入口视为同一实现。

## 代码与协议

复现运行时基于 `f565248491b13ded54c66b4995e338241e4b8e22`，叠加九个已测源文件，
包括 RoboCasa launcher、原始 HTTP 响应归档、Codex 用量跟踪和错误分类修正。
这些文件按原始字节保存在 overlay（外部资源 `robouse_rsi/reproduction/data/overlay`），
恢复时不会改写导入、提示词或控制参数。

源码清单（外部资源 `robouse_rsi/reproduction/data/runtime-files.json`）包含 621 个文件。
清单本身的 SHA-256 为
`cc3c74ac40535f7b3c438daeecdcb23a2212e374f3feb383d9cdb3481e85eb43`，
与已执行的 PyRUA-Lean RoboCasa 部署协议相同。准备和每次启动前均核对这些文件。

发布清单（外部资源 `robouse_rsi/reproduction/data/manifest.json`）固定以下来源和协议：

- PyRUA-Lean：原始 `a8ed9fab9084c971d684136faf6d21e1afabd5b0`。
  RoboDojo 使用 `robodojo_xpl_rgb`、`no-vla`、按需图像、pure feedback，
  API 模型 `gpt-6-astra/high`，100 次决策、5400 秒；七个 random 任务使用 seed 0、
  layouts 5–29。原始 `play_episode` 和原语来自该干净 checkout。
- PyRUA-Lean RoboCasa365：RPent 固定为
  `886b3b274d3dd30bbc15615ea512d65ae90bc8b3`，使用官方 RoboCasa host 和完整 RLDX 原语。
  Composite-Seen 协议为 16 个任务 × seeds 1–25、每回合 100 次决策、7200 秒、空记忆，
  模型为 API `gpt-6-astra/high`。官方 host 可提供深度、world map 和成功谓词，
  其观测契约与 RoboDojo RGB 基线不同。
- HexaShell：公开冻结工具固定为 `d1a2a24dc4c528a652b359fd689398530ef941d8`，
  使用持续 shell 会话和公开 task recipe/notes。修复后复测固定 `f565248` 的 TCP
  路径预算算法，模型为 Codex `gpt-6-astra/medium`、7200 秒、60 次计预算命令；
  三个复测任务各运行 standard/random、seed 0、layouts 5–29。
  更早的修复前实验应保留其原始版本标识。

这里的来源固定和 CPU 检查不构成新的机器人成功率测量；既有实验仍使用各自的原生评分。

## 准备代码

从本仓库根目录执行，使用 Python 3.10+ 与 Git。准备过程下载固定源码，
不会安装 Python 包、下载模型、启动仿真或调用模型 API。

```bash
python -m pip install -e '.[runtime,hexashell,pyrualean]'
python -m robouse_rsi reproduce show
python -m robouse_rsi reproduce prepare \
  --root "$PWD/data/reference-baselines" --robodojo --robocasa
python -m robouse_rsi reproduce verify --root "$PWD/data/reference-baselines"
```

目标目录必须不存在；失败时清理本次临时目录。`--robodojo` 安装固定的 RoboDojo
和其 IsaacLab fork，应用随实验保存的三个 RoboDojo 文件及十五个 IsaacLab 文件补丁。
`--robocasa` 安装固定 RPent。两者可按需选择；默认还会准备 PyRUA-Lean 和 HexaShell。
实际仿真依赖、资产与模型由用户指定，参考[环境指南](../environment/README.md)。

准备完成后，`data/reference-baselines/reproduction-configs/` 中有三份配置。
修改 PyRUA-Lean 配置中的 `policy_python`，需要时设置 `base_url` 和密钥环境变量名。
RoboDojo 还需通过配置或 `SAM3_CHECKPOINT_PATH` 提供 SAM3 权重。
HexaShell 可配置 `codex_bin` 和只读的 `agent_python_packages` 科学计算包目录；
其依赖 Linux、bubblewrap 和已登录的 Codex CLI。

运行时需在复现目录对应解释器中安装依赖；启动前可使用 `--check` 核对导入。
路径参数相对于调用命令时的目录解析，`--python` 可指定复现 CLI 的解释器。
该入口在子进程中设置独立 `PYTHONPATH`，不在合并版进程中混用当前 `robouse_rsi` 包与固定版本的 `openrsi` 包。

## PyRUA-Lean / RoboDojo

```bash
python -m robouse_rsi reproduce pyrualean --root "$PWD/data/reference-baselines" -- \
  --config "$PWD/data/reference-baselines/reproduction-configs/pyrualean-robodojo.json" \
  --task stack_bowls --variant random --seed 0 --layout 5 --gpu 0 \
  --sim-python /absolute/path/to/isaac-python --data-root /absolute/path/to/robodojo-data \
  --output "$PWD/runs/pyrualean-reference-001" --dry-run
```

核对预览后去掉 `--dry-run` 执行。仿真使用 Isaac Sim 5.1 及匹配的布料/IsaacLab 环境。
资产目录应包含 `Assets/Eval_Layout/RoboDojo/arx_x5/0/`。每回合指定新的输出目录。

## PyRUA-Lean / RoboCasa365

策略环境使用独立 Python 3.10。按固定 RPent 中的
`robots/robocasa/eval/target50-constraints.txt` 安装 RoboCasa/RLDX 依赖；
实际实验版本、三个依赖源码归档的 URL/SHA-256 和 RLDX 权重 revision 保存在
依赖清单（外部资源 `robouse_rsi/reproduction/data/robocasa-dependencies.json`）。
在该环境中安装准备好的 PyRUA-Lean 和 `RPent[rlinf]`。
本次实验的 RoboCasa counter 确定性修正将
`list(set(valid_geoms))` 替换为 `list(dict.fromkeys(valid_geoms))`；
应在本次独立安装的 `robocasa/models/fixtures/counter.py` 中应用，避免修改共享环境。
修正后该文件的 SHA-256 为
`cc72124e9d05b39f0f50617c9f94ed5abe73ab6205636eb42ea367dfda521a74`。

```bash
python -m robouse_rsi reproduce pyrualean --root "$PWD/data/reference-baselines" -- \
  --robot robocasa \
  --config "$PWD/data/reference-baselines/reproduction-configs/pyrualean-robocasa.json" \
  --rpent-root "$PWD/data/reference-baselines/third_party/RPent" \
  --robocasa-assets-path /absolute/path/to/robocasa-assets \
  --vla-model-path /absolute/path/to/RLDX-1-FT-RC365 \
  --task KettleBoiling --suite target --seed 1 --gpu 0 \
  --max-turns 100 --budget-s 7200 --output "$PWD/runs/pyrualean-robocasa-001" --dry-run
```

已有共享 VLA 服务时，可用 `--vla-endpoint http://127.0.0.1:PORT` 替代模型路径。
launcher 固定 RLDX 40 chunks、每 chunk 8 步、settle patience 999。
`--dry-run` 不加载依赖或调用模型，`--check` 检查策略解释器中的导入。
同一个 launcher 也支持 Target50；原子任务使用 40 次决策，复合任务使用 100 次。
任务范围、种子和记忆协议应随结果分别报告。

## HexaShell / RoboDojo

```bash
ROBOUSE_RSI_HEXASHELL_TRACE_USAGE=1 python -m robouse_rsi reproduce hexashell \
  --root "$PWD/data/reference-baselines" -- \
  --config "$PWD/data/reference-baselines/reproduction-configs/hexashell-robodojo.json" \
  --task sort_nesting_dolls_by_size --variant random --seed 0 --layout 5 --gpu 0 \
  --sim-python /absolute/path/to/isaac-python --data-root /absolute/path/to/robodojo-data \
  --output "$PWD/runs/hexashell-reference-001" --dry-run
```

每个输出目录保留原有 `invocation.json`、方法记录、原生判定、调用用量和视频。
统一入口还会在已创建的输出目录写入 `reference-runtime.json`，记录发布清单、
运行时版本、源码清单哈希、已启用的来源/补丁以及退出码。
未收到 HTTP 响应的请求仍只记录传输错误；模型自述完成不覆盖原生成功判定。

## 维护固定版本

发布数据位于 reproduction/data（外部资源 `robouse_rsi/reproduction/data`）。overlay 使用 `.txt`
后缀保存原始 Python 文件，作为包数据分发，避免被格式化工具改写实验源码。
改进实现时应发布新的来源/哈希和实验配置；不要修改已用于现有结果的快照后继续沿用原版本标识。
上游 Apache-2.0、RoboDojo/IsaacLab 的许可随各固定 checkout 保留；
合并版的来源与许可记录见[第三方组件说明](../third_party/readme.md)。
