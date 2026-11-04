# RoboProbe 融入 OpenRSI

RoboProbe 的 Inspect joint 和 Inspect EEF 已重组到 OpenRSI 现有分层中。OpenRSI 的目录框架、通用服务契约、四种 method 和原有运行入口保持原有职责；新增能力通过现有 CLI、launch 和 RoboDojo host 接入。运行时不需要原 `~/weisheng/RoboProbe` 目录，也不需要安装名为 `XPolicyLab` 的兼容包。

来源是本地 RoboProbe revision `3c0bc68383a75bf3fa2d7bfc5ab1d1241c7e171e`。原仓库保持原样。许可证和修改说明保存在 [Apache-2.0](../licenses/RoboProbe-Apache-2.0.txt) 和 [NOTICE](../licenses/RoboProbe-NOTICE.txt)。

## 代码落点

| RoboProbe 原功能 | OpenRSI 中的位置 |
| --- | --- |
| Inspect 的工具调用、观察—规划、工具修正、LLM 调用预算 | `components/agent/roboprobe/joint.py` |
| Inspect EEF、目标姿态、路径重采样、夹爪插值 | `components/agent/roboprobe/eef.py`、`components/actions/roboprobe_*.py` |
| 历史压缩、图像/文字 ICL、上轮尝试记忆 | `components/memory/roboprobe_*.py` |
| RGB 预处理、双臂说明、提示模板与 42 个任务 recipe | `components/agent/roboprobe/`、`config/roboprobe_prompts.py`、`config/prompts/roboprobe/` |
| 内部观测/动作类型和模型/基础设施错误 | `core/roboprobe.py`；不替换现有 `core.types` |
| 模型配置、环境变量校验、manifest | `config/roboprobe.py`、`config/roboprobe_batch.py` |
| Chat / Responses 转换、重试、多密钥切换、隔离 HTTP 子进程 | `integrations/providers/roboprobe*.py`、`cli/roboprobe_worker.py` |
| 官方观测、机器人实际限位/控制频率、Cartesian planner | `integrations/benchmarks/roboprobe/` |
| episode 执行、预算回执、错误隔离、逐步图像和 transcript | `runtime/roboprobe/` |
| 单任务/显式布局列表启动 | `runtime/launch/roboprobe.py`、`cli/roboprobe_commands.py`、`config/launch/roboprobe_*.yaml` |
| 结果发现、官方样本选择、维度统计、效率、补布局规划、轨迹 HTML、进度 SVG | `analysis/roboprobe/`、`cli/roboprobe_analysis.py` |
| 上游已发表的 2100 结果 JSON | `config/references/roboprobe/`；作为参考数据保留 |

组件通过注入的 `client.complete(messages, tools)` 调用规划模型，EEF 通过注入的 `planner` 请求路径；组件不导入接入层或 Runtime。HTTP 进程属于接入层，CLI 只提供工作进程入口。原有架构测试继续检查这些边界。

## 启动

在 OpenRSI 使用的 Python 环境中安装可选依赖：

```bash
python -m pip install -e '.[runtime,roboprobe]'
python -m openrsi evaluate roboprobe --help
python -m openrsi analysis roboprobe --help
```

先预览命令，不调用模型或仿真：

```bash
python -m openrsi launch --config openrsi/config/launch/roboprobe_eef.yaml --dry-run
python -m openrsi evaluate roboprobe \
  --data-root /path/to/data-containing-Assets \
  --output runs/roboprobe-smoke --dry-run
```

真实执行需要按照 [OpenRSI 环境安装](../environment/README.md) 准备带 OpenRSI 兼容补丁的 RoboDojo、IsaacLab、机器人及任务资产，并提供模型 API。EEF 还需要官方机器人管理器的 Cartesian planner。默认 manifest 只运行 `general_pickup / seed 0 / layout 0`，不是完整官方评测。

```bash
export L3_INSPECT_PLANNER=astra
export L3_INSPECT_BASE_URL=https://your-provider.example/v1
export L3_INSPECT_API_KEY_ENV=OPENAI_API_KEY
# 通过本机已有的密钥管理方式设置 OPENAI_API_KEY。

python -m openrsi evaluate roboprobe \
  --mode eef \
  --sim-python /path/to/robodojo-venv/bin/python \
  --data-root /path/to/data-containing-Assets \
  --output runs/roboprobe-eef
```

将 `--mode eef` 改为 `--mode joint` 可运行关节目标版本。API 和 `L3_INSPECT_*` 配置沿用源项目的含义；服务地址必须显式配置。`--sim-python` 对应环境也必须能导入 OpenRSI 及 `roboprobe` 依赖。已有 YAML 可通过 `launch --set sim_python=... --set data_root=... --set output=...` 覆盖。

运行最终进入现有 `serve robodojo --rollout roboprobe_eef` 或 `roboprobe_joint`。这里没有额外策略服务器，传入 `--port 0` 只满足现有 host 的参数接口。EEF 模型提出末端目标，官方 planner 将其转换为关节轨迹，所以两个 rollout 均配置 `action_type=joint`。当前接入使用 `eval` backend；`steppable` 会明确拒绝。

### 保持 RoboProbe 参考运行默认

原生 batch 和直接 host 采用源项目固定布局脚本的默认配置；未设置或为空的项才补默认，显式实验覆盖仍会记录在 transcript 中。**Inspect EEF 默认 170 次模型调用，Inspect joint 默认 100 次**；170 次是上限，不要求每条轨迹必须用完。环境步数由 RoboDojo 每个任务的 `step_lim` 决定，例如 `general_pickup` 为 200 步。默认不传 `--max-steps`，也不覆盖 `L3_INSPECT_ENV_STEP_LIMIT`。

参考启动脚本使用 `L3_INSPECT_KEEP_ALL_IMAGES=0`、`L3_INSPECT_IMAGE_HORIZON=2`，即保留最近两轮图像；这与策略类单独实例化时的完整图像历史默认不同。Astra 使用 `medium` 推理强度，固定布局调用硬超时为 90 秒（Kimi 为 `high`、240 秒）。RGB 观测、task recipe、`move_eef` / `give_up` 工具、动作限速及官方评分保持来源项目语义。原普通 `eval.sh` 不设置调用硬超时；此处明确采用 `run_fixed_layout.sh` 的保护期限。

### 使用本机已登录的 Codex

已通过 ChatGPT 登录本机 Codex 时，可显式选择 `L3_INSPECT_TRANSPORT=codex`。这一路复用 OpenRSI 现有 `codex_structured` 服务，不需要 `L3_INSPECT_BASE_URL` 或 `OPENAI_API_KEY`；默认 `http` 路径仍按上一节配置。

```bash
export L3_INSPECT_TRANSPORT=codex
export L3_INSPECT_PLANNER=astra
# 清除此前连通性测试的临时预算，使用 EEF 自身的 170 次默认。
unset L3_INSPECT_MAX_LLM_CALLS L3_INSPECT_ENV_STEP_LIMIT
export L3_INSPECT_KEEP_ALL_IMAGES=0 L3_INSPECT_IMAGE_HORIZON=2
export L3_INSPECT_REASONING_EFFORT=medium L3_INSPECT_HARD_TIMEOUT_S=90

python -m openrsi evaluate roboprobe \
  --mode eef \
  --sim-python /path/to/robodojo-venv/bin/python \
  --data-root /path/to/data-containing-Assets \
  --output runs/roboprobe-codex-reference
```

该示例只选择一个布局，调用预算和策略参数沿用 EEF 参考默认，不是官方 2100 汇总。仿真 Python 必须安装 `runtime` 和 `roboprobe` 依赖，进程的 `PATH` 中需要可用的 `codex`；可通过 `L3_INSPECT_CODEX_BINARY` 指定可执行文件。推理强度支持 `low/medium/high/xhigh`。Codex 传输层的独立默认超时为 360 秒，固定布局入口还应用 90 秒硬超时，因此 Astra 的实际调用期限为两者较小值，即默认 90 秒；显式设置 `L3_INSPECT_HARD_TIMEOUT_S=0` 会关闭这个硬期限，属于实验覆盖。

Codex 每轮以独立、只读的 CLI 进程接收 RoboProbe 保留的完整消息历史、执行反馈和按顺序附加的 RGB 图像，并输出一个符合 schema 的工具决策。shell、web 和委派工具关闭。严格 JSON schema 将开放的 `targets` 字典临时编码为 `{key,value}` 列表，接入层在交给原策略前恢复字典并校验；动作仍由原 RoboProbe 策略和 RoboDojo 执行。它使用 CLI 结构化输出，并非上游 HTTP Responses 原生工具调用；因此运行结果应注明 transport，不能直接视作上游已发表成绩的复现。

每次调用的 prompt、图像、schema、输出、事件日志和实测 token 用量保存在 `<case>/roboprobe/<run-id>/codex/<logical-session>/call-XXXX/`。`L3_INSPECT_CODEX_DIR` 可覆盖证据根目录；CLI 启动时会将相对路径转为绝对路径，避免模拟器切换工作目录后写错位置。`roboprobe-response.json` 和 transcript 中的 `response.codex` 保留 Codex thread ID、请求型号、推理强度和证据目录。若 CLI 事件未报告实际型号，`reported_model` 为 null，`model_source` 明确标记为 `requested`；token 用量只使用 CLI 返回的实测值。

## 布局列表和记录

批次使用显式 layout ID，避免把有缺号的官方选择误写成 `0–49`：

```json
{
  "schema_version": "openrsi-roboprobe/v1",
  "tasks": [
    {"name": "general_pickup", "dimension": "Open", "layouts": [0, 2, 55]}
  ]
}
```

将其保存到文件并传入 `--manifest`。任务名、维度、布局类型和重复项会检查。每个案例使用独立模拟器进程，保存在 `--output/<task>/seed-<seed>-layout-<layout>/`；`batch.json` 记录实际命令和退出码。已有案例产物或批次记录会在启动前拒绝覆盖。进程失败即停止批次，避免将服务中断计为机器人失败。

每例的 `roboprobe/<run-id>/layout-<id>/l3_inspect_transcript.json` 保留模型请求、工具调用、真实执行步数和停止原因；原生 `_result.json` 仍由 benchmark 写入。控制循环按实际执行前缀更新记忆，尊重环境提前结束和 `--max-steps`。RGB 通道不做额外 BGR 互换；模型输入继续使用公开 RGB、机器人本体状态和指令。

上游模型条件、recipes 和 JSON 参考结果保留，迁移本身不构成其已发表成功率的复现。`L3_INSPECT_*` 中的探测、ICL、视觉变换等开关会改变实验条件，应随 transcript 保留。

## 离线分析

```bash
python -m openrsi analysis roboprobe discover \
  --eval-root /path/to/eval_result/RoboDojo --trace-root /path/to/roboprobe

python -m openrsi analysis roboprobe scores \
  --eval-root /path/to/eval_result/RoboDojo --trace-root /path/to/roboprobe \
  --allow-partial --output runs/report.json

python -m openrsi analysis roboprobe progress --output runs/roboprobe-progress.svg

python -m openrsi analysis roboprobe trace \
  --trace-dir /path/to/run-id/layout-0 \
  --video-dir /path/to/native-video-directory --output runs/trace.html
```

`discover` / `scores` / `efficiency` / `compare` 的 `--eval-root` 也可直接指向上述原生批次根目录或单 case，自动查找对应 transcript 并识别 planner；缺失模型元数据时标记 unknown。`scores` / `efficiency` 默认拒绝缺槽位的完整官方汇总；`--allow-partial` 显式输出覆盖缺口。历史 2100 的 checkpoint/cell 选择需传 `--published-selection`。`progress` 默认绘制上游参考 JSON。轨迹 HTML 关联本地 MP4，需要 `ffprobe` 读取视频信息。

`lite` 接收含 task、dimension、episodes、successes 的结果列表。五个维度未齐全时 `lite_average` 为 null；它始终不会声明为官方 2100 分数。`compare`、`layout-fill` 和分片/resume 合并入口 `shards` 的参数见各自 `--help`。

## 旧部署设施的处理

源仓库的空 `model.py`、`XPolicyLab.py` 包别名、TCP/WS 策略服务器以及依赖父工作区的 `deploy.yml`、install/eval shell 由 OpenRSI 现有 host 和生命周期管理替代。图像解码复用 OpenRSI 已有共享实现。机器驱动安装、模拟器补丁和资产下载仍使用 `environment/`、`assets` 现有设施。

旧 Ray 集群 worker 管理、HF 上传、特定机器 sweep/watch 脚本未移植为第二套部署系统；本次提供本地串行、每案例独立进程的显式布局批次。相机复现/安装诊断脚本、社区榜单素材和仓库 CI 不属于运行时模块，继续保留在源仓库。原 RoboProbe 的 `AGENTS.md` 不复制进目标项目，以免其父工作区和包名规则覆盖 OpenRSI 的架构。

## 验证范围

迁移回归包括 joint/EEF 工具行为、限位与插值、RGB/ICL、任务 recipes、Responses 转换、provider 重试与隔离进程、实际执行回执、基础设施故障隔离、官方结果选择和原生 CLI 启动预览。OpenRSI 原有分层约束继续执行，打包时检查任务 Markdown 和参考 JSON 随 wheel 分发。

2026-11-03 离线验证：`pytest -q -k 'not CurrentDispatchTests'` 为 **606 passed、6 deselected、6 subtests passed**。新增/修改 Python 文件的 Ruff 检查通过。wheel 已构建并安装到仓库外的临时目录，确认 42 个 recipe、4 个参考/manifest JSON、两种启动 YAML 和 Worker 均随包提供，原生入口预览和进度图导出可用。该验证使用 Python 3.10 和源项目固定的 OpenAI SDK 3.8.0，不访问真实模型。

同日补齐 `third_party/RoboDojo` 子模块，固定提交 `f57e1633ffed59761bc8e568cfe7530c4b33381c`，并应用仓库已有的 `robodojo-sim6.patch` 和 `robodojo-openrsi-services.patch`。RoboDojo 的 204 个文件与依赖锁文件校验一致；补跑 `tests/test_icl_ik_execution.py` 为 **8 passed**，包括首次因缺源码未运行的 6 项 dispatch 测试。

同日补齐嵌套 IsaacLab `afca7b09d60d8beb9c1cb28b43066499940b969b` 和 cuRobo `d17b54ce32cba095c0b000c4c58777075d11de0e`，在 `.venvs/roboprobe-sim` 创建独立 overlay 环境，复用本机已有 Isaac Sim 5.1 / Python 3.11 安装。当前 `data/robodojo` 只准备了 `general_pickup`、`stack_blocks` 的 seed 0 / layout 0 所需资产；按资产版本 `269457a3b42d8d0ae69898a601f2c1487c2f826e` 的 Git/LFS 内容校验，原布局未修改。依赖仍使用本机已有安装，复制本仓库到新机器后需要重新准备仿真环境。

Codex 接入及后续边界修复后的离线回归合计 **631 项测试通过、6 项 subtests 通过**，日志为 `runs/roboprobe-preflight/final-tests.log`。其中 8 项本机 TCP 测试在允许本地 socket 的环境中补跑通过。真实轨迹的评分与这些离线回归分开记录，均不构成上游 2100 成绩的复现。

2026-11-03 按用户要求只运行 **1 条临时连通性轨迹**：`general_pickup / seed 0 / layout 0`，Inspect EEF，本机 Codex 登录，配置模型 `gpt-6-astra`、reasoning effort `medium`。官方环境上限为 200 步，模型预算被临时设为 20 次，图像历史当时为完整保留。真实观察、模型决策、官方 cuRobo 路径规划、动作反馈、视频落盘和官方评分全流程正常结束，进程退出码为 0；实际调用模型 20 次、执行 117 步。最后一次模型调用仍是 `move_eef`，随后执行器因 `LLM call budget exhausted` 自动结束；按源项目效率分析分类是 **`budget_give_up`**，不是模型主动 `give_up`。官方 `success=false`、`score=0.0`。这证明该连接方式的单条执行链路可用，不代表参考默认预算下的任务表现。

证据位于 `runs/roboprobe-astra-smoke-20261103/`：`summary.json` 汇总结果，`trace.html` 提供三路视频和逐步动作回放，`eef/` 保存原生 `_result.json`、MP4、完整 transcript 和 Codex 请求回执。回放页已通过 Chrome 加载并保存 `trace-preview.png`；视频每路 138 帧、640×480、25 FPS，模型等待时间不计入视频。

相机同步参数、EEF 静止路径与夹爪联合动作边界、进行中成功状态显示三处修复是在该进程启动后落地，仅经过离线回归。按用户“一条轨迹”的要求没有再启动复跑。transcript 的 revision hash 在写出时读取磁盘，不能视为该进程加载源码的精确快照；原始轨迹证据保持不变。

用户随后要求保持 RoboProbe 标准：推荐脚本已移除 20 次预算和额外环境步数覆盖，原生入口已补齐参考脚本的图像历史与固定布局调用期限。此前将 EEF 默认说成 100 次、将自动预算终止说成模型主动放弃的描述已更正。既有 20 次轨迹不会被重新标作参考配置结果。

用户再次明确要求测试后，另行执行 **1 条参考默认配置轨迹**，保存在 `runs/roboprobe-astra-reference/`。任务仍是 `general_pickup / seed 0 / layout 0`，EEF/Astra/Codex，预算 170 次模型调用、任务上限 200 步、最近两轮图像、medium 推理、90 秒调用硬期限。实际使用 **18 次模型调用、77 个环境步**，官方成功判定 **true**，聚合任务分 **100.0**（单条 detail score 为 **1.0**），进程退出码 0。环境在完成抓取目标后终止，分类为 `env_end`，不是预算终止或模型放弃。

新轨迹三路官方视频均为 **93 帧、25 FPS、3.72 秒**，回放保存在 `trace.html`，实际配置与评分分别见 `resolved-config.json`、`summary.json`。运行前保存 `source_manifest.json`，结束时核验源码未在执行期间变化；结束后仅修正 viewer 将已完成的 `termination_reason=null` 显示为 `env_end`，避免标题误写 running，相关 8 项测试通过。三路视频已用 Chrome 验证加载。本次成功仅代表该单布局，不构成完整榜单成绩。
