# OpenRSI

OpenRSI 的第一个方法接入是 **RoboICL ICL baseline**：冻结的多模态模型根据示范、当前 RGB / 本体状态和本回合交互历史，生成动作段并接收执行反馈。

这版保留现有目录框架，以固定版本的原版 RoboICL 为方法实现。OpenRSI 负责配置、启动、预检和结果汇总；RoboICL 负责示范校验、模型请求、anchored history、动作执行与原生评分。策略和仿真仍使用两个 Python 环境。当前是**独立回合级接入**，尚未接到 RPent 的 Toolkit，也没有加入 RoboRAG 的检索或 MCP 服务。

## 快速查看

OpenRSI 入口只依赖 Python 3.10+ 标准库。先初始化固定版本的依赖：

```bash
git submodule update --init --recursive
python -m cli.main --help
python -m cli.main plan --config config/roboicl.example.json
python -m unittest discover -s tests -v
```

`plan` 只解析配置、方法版本、示范路径与历史策略，不启动仿真、不请求模型，也不证明环境已准备完毕。离线测试只需初始化第一层 `third_party/RoboICL`；原生运行需要其全部子模块。

## 准备原生环境

按 [RoboICL 安装指南](third_party/RoboICL/README.md#installation) 准备 Linux / NVIDIA / Isaac Sim 5.1，以及独立的策略 Python 环境。其模拟器依赖不能通过安装 OpenRSI 入口自动获得。

已有两个环境时，在对应环境安装上游要求：

```bash
export ICL_POLICY_PYTHON=/absolute/path/to/policy/bin/python
export ICL_SIM_PYTHON=/absolute/path/to/simulator/bin/python
"$ICL_POLICY_PYTHON" -m pip install -r third_party/RoboICL/setup/requirements-policy.txt
"$ICL_SIM_PYTHON" -m pip install \
  -r third_party/RoboICL/setup/requirements-sim.txt \
  -c third_party/RoboICL/setup/constraints-sim.txt
```

按上游工具准备固定版本的资源和一个示范。资产及 TRAIN 数据体积较大，不随 Git 提交；已准备好可验证的数据目录可直接复用。

```bash
"$ICL_POLICY_PYTHON" third_party/RoboICL/setup/fetch_assets.py \
  --data-root "$PWD/data/roboicl" --cache /absolute/path/to/robodojo-assets-cache
"$ICL_POLICY_PYTHON" third_party/RoboICL/setup/fetch_reference.py deposit_coin \
  --data-root "$PWD/data/roboicl"
```

资产工具生成 `.roboicl-assets.json`；示范工具生成带校验记录的 TRAIN bundle。上游启动器检查版本、布局、示范来源与动作协议。不要手写“已通过”清单或跳过这些检查。

## 配置与单例运行

```bash
cp config/roboicl.example.json config/local.json
```

编辑 `config/local.json` 的 `policy_python`、`sim_python` 和 `data_root`。所有相对路径均相对于配置文件所在目录；解释器符号链接保留原样，以免丢失 venv。示范按上游固定规则从 `data_root/runtime-data/<task>/` 读取，可直接复用已有的同结构数据目录。可用 `conda_exe` 指定需激活环境的 Conda 可执行文件。

- 默认 `shots: 1` 选用上游 `one_shot_j12_b12`：12 个示范动作块及 12 个 live history 块。
- `shots: 0` 选用上游 `zero_shot_b25`：无 TRAIN 示范，保留 25 个 live history 块。
- 动作时域沿用上游按任务配置。首版不重写 prompt、示范选择、历史压缩、控制器或模型传输。
- one-shot 使用上游已发布的任务/示范清单；不是所有 RoboDojo 任务都有该配置。

模型服务通过外部环境配置，不把 key 写入 JSON 或提交到 Git。配置中的 `endpoint` 优先于 `ASTRA_ENDPOINT`，需是完整的 Responses URL。OpenRSI 会移除上游 profile 内默认的第三方 relay 地址，避免仅因选择 one-shot 而隐式切换服务商。实际模型始终使用配置中的 `model`。

```bash
export ASTRA_ENDPOINT=https://api.openai.com/v1/responses
# 通过自己的环境/密钥管理方式设置 ASTRA_API_KEY；不会自动读取 .env。
```

逐级检查，每次使用新的输出目录：

```bash
# 路径、版本、布局、示范文件是否具备；不导入仿真器
python -m cli.main doctor --config config/local.json

# 执行原版 runner 的完整 dry-run 预检；不启动仿真或请求模型
python -m cli.main check --config config/local.json --output runs/icl-check-001

# 真实加载仿真并验证相机；不请求模型、不派发策略动作、不评分
python -m cli.main capture --config config/local.json --output runs/icl-capture-001

# 完整 ICL 回合：会启动仿真并调用所配置的模型服务
python -m cli.main run --config config/local.json --output runs/icl-run-001
```

某些 Isaac Sim 安装需要 `ROBOICL_SIM_LD_PRELOAD`，或通过 `conda_exe` 激活环境。已接受 NVIDIA Kit 许可的安装，在非交互运行前需设置 `OMNI_KIT_ACCEPT_EULA=YES`，避免启动过程等待终端输入。使用本机环境的真实路径；详见上游安装说明。Ctrl-C / SIGTERM 会转交给 RoboICL，由它清理其拥有的策略与仿真进程。

## 输出与判定

每次运行写入独立目录：

```text
runs/icl-run-001/
  method.json       方法版本、运行配置、示范/历史策略和 profile 哈希
  profile.json      本次传给 RoboICL 的实际 profile
  invocation.json   子进程参数与工作目录；不保存环境变量或 API key
  runner.log        上游启动器日志；预检失败时先看这里
  result.json       OpenRSI 汇总状态与原生结果
  native/           原版 run/harness/status、模型轨迹及 RoboDojo 评分
```

`completed` 表示该运行模式完成；`scored` 表示取得所选场景的原生评分；`success` 来自原生任务结果，未评分时为 `null`。一个完成的原生失败回合可返回退出码 0，同时 `success: false`。原生成功但伴有策略错误的回合会保留评分，并标为 `completed: false`。预检/相机初始化永远不是任务成功。不要把上游论文结果或本机历史结果当成本分支的重新评测成绩。

## 代码归属

```text
agent/llm_client.py      显式模型服务配置；实际推理由 RoboICL 实现
config/settings.py      严格配置解析与路径处理
memory/store.py         已发布 TRAIN bundle 的路径解析
memory/compressor.py    展示实际历史策略；压缩仍由上游实现
robot/policy.py         固定版本 RoboICL 回合适配器
runtime/state.py         独立运行目录与配置快照
runtime/monitor.py       启动、中断转发、结果收集
benchmark/env_wrapper.py 环境预检与原生结果核对
cli/main.py              plan / doctor / check / capture / run
third_party/RoboICL      固定版本 Git 子模块，保留 MIT 许可
```

其余原有占位文件留给后续方法、硬件和工具模块。本分支没有填入未经实现的通用抽象，也没有改动其他分支的 `third_party/RPent`。

进一步复用 RPent 时，应在明确观测、动作与执行回执契约后适配 RoboICL policy；当前回合适配器不应被包装成一个无限嵌套的第二规划循环。

## 本次验证

[验证记录](docs/icl-validation.json)：17 项 OpenRSI 接入/子进程测试、13 项上游离线测试通过；原版 one-shot 预检通过；`classify_objects` seed 0 / standard layout 0 的原生相机探测通过，取得 30 张有效观测图像。没有配置模型 API 密钥，因此没有运行模型控制回合或产生新的任务成绩。首轮相机探测的非交互启动配置失败也保留在记录中。
