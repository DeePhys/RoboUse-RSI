# 原生工具会话与参考模型

这套配置让 LLM 在一个持久 SDK 会话里读取经验、调用 SAM3 定位、委托 Pi0.5 或执行运动原语。OpenRSI 的 runtime 执行动作并返回真实回执；SDK 管理模型会话和上下文压缩。第三方只提供 SDK、模型和 benchmark，不导入 RPent。

## 依赖与下载

需要 Linux、NVIDIA GPU、本机 Codex 登录，以及已配置好的 RoboDojo / Isaac Sim 5.1 环境。仿真准备见 [环境指南](../environment/README.md)。本机 RTX 4090 24GB 同时运行仿真、Pi0.5 和 SAM3 时约占 23GB 显存。

源码固定版本见 [model-sources.json](../environment/model-sources.json) 和 [benchmark-sources.json](../environment/benchmark-sources.json)。将源码检出到清单中的目录，分别准备 Python 3.11 环境。以下命令从项目根目录运行：

```bash
uv venv --python 3.11 .venvs/planner
uv venv --python 3.11 .venvs/reference-policy
# env -u 仅影响当前命令，不改系统代理设置。
env -u HTTP_PROXY -u HTTPS_PROXY -u ALL_PROXY -u http_proxy -u https_proxy -u all_proxy \
  uv pip install --python .venvs/planner/bin/python \
  --index-url https://pypi.org/simple -r environment/native-planner-requirements.in
env -u HTTP_PROXY -u HTTPS_PROXY -u ALL_PROXY -u http_proxy -u https_proxy -u all_proxy \
  uv pip install --python .venvs/reference-policy/bin/python \
  --index-url https://pypi.tuna.tsinghua.edu.cn/simple \
  -r environment/reference-policy-requirements.in
# 在已有仿真环境中安装参考 benchmark 包；不重新解析其大体积依赖。
uv pip install --python .venvs/robodojo-cloth/bin/python --no-deps \
  -e third_party/robodojo-runtime
```

Pi0.5 使用 RoboDojo 官方 `59999` checkpoint，SAM3 使用 `facebook/sam3`。下载清单包含 tokenizer，并固定仓库 revision、文件长度和可用的 SHA256；默认忽略环境代理，支持断点续传：

```bash
python -m openrsi assets download \
  --manifest openrsi/config/assets/robodojo_pi05_sam3.json \
  --destination . --receipt runs/reference-assets.json
```

Pi0.5 大文件走 `hf-mirror.com`，SAM3 走 ModelScope。模型原始权重合计约 16GB，转换后的 Pi0.5 另占约 7GB。下载后的 receipt 保存实际 SHA256；不会因为修改全局代理而影响其他程序。只有显式 `--allow-proxy` 才读取环境代理。

```bash
JAX_PLATFORMS=cpu CUDA_VISIBLE_DEVICES='' \
  .venvs/reference-policy/bin/python -m rlinf.utils.ckpt_convertor.convert_openpi_jax_to_python \
  --checkpoint-dir data/checkpoints/pi05_robodojo_59999_jax \
  --config-name pi05_aloha \
  --output-path data/checkpoints/pi05_robodojo_59999_torch
mkdir -p data/checkpoints/pi05_robodojo_59999_torch/RoboDojo/arx_x5
cp data/checkpoints/pi05_robodojo_59999_jax/assets/arx_x5_sim/norm_stats.json \
  data/checkpoints/pi05_robodojo_59999_torch/RoboDojo/arx_x5/norm_stats.json
```

这里 `pi05_aloha` 是转换器使用的网络结构配置；推理使用 `pi05_robodojo_arx_x5`。配置里的 tokenizer 指向 `data/tokenizers/paligemma/tokenizer.model`，应使用官方 PaliGemma tokenizer（本机已验证 MD5 `1420adc9856720a559e8a87284b195e2`），不更换词表。

**checkpoint 的排列需要显式配置。** 指定 `59999` 的训练状态、动作与归一化统计采用 `[左臂6, 左夹爪1, 右臂6, 右夹爪1]`。参考 RLinf 接口默认却按 `[左臂6, 右臂6, 左夹爪1, 右夹爪1]` 处理。本项目示例设置 `checkpoint_layout: interleaved`，在适配边界重排输入/输出，并将增量动作 mask 修正为 `(6,-1,6,-1)`。权重和网络不变。`grouped` 保留字面参考行为用于诊断，不能用于该 checkpoint 的有效结果比较。

## 运行

[单轮配置](../openrsi/config/experiments/native_tool_robodojo.yaml) 使用 `gpt-6-astra / medium`、SAM3、Pi0.5 horizon 50、5 次去噪、最多 40 次模型响应。抓取委托默认最多 8 个 chunk；机器人完成任务时立即停止剩余动作。

[探索配置](../openrsi/config/experiments/native_exploration_robodojo.yaml) 增加独立提炼角色、经验发布和最多两次尝试，成功即停。两个配置中的解释器、权重和记忆目录均可替换。模型名称和推理强度在 `services.model.settings` 中设置。

```bash
mkdir -p data/memory/reference-robodojo
# 仅在首次创建空库时初始化索引，保留已有经验。
test -f data/memory/reference-robodojo/MEMORY.md || \
  printf '# Memory\n\nNo published experience yet.\n' > data/memory/reference-robodojo/MEMORY.md
# 使用已接受许可并设置好 EULA 环境变量的终端。
PYTHONPATH=. .venvs/robodojo-cloth/bin/python -m openrsi serve robodojo \
  --task general_pickup --layout 0 --seed 0 --data-root data/robodojo \
  --results-root runs/native-exploration \
  --runtime-backend steppable --placement-settle-steps 1000 \
  --rollout agent \
  --agent-config openrsi/config/experiments/native_exploration_robodojo.yaml \
  --max-steps 700 --headless --enable_cameras
```

`max-steps` 是上限，仍服从任务自己的限制。`general_pickup` 原生上限为 200 步。新运行使用新的结果目录，避免覆盖审计文件。

只读复用：取探索配置中的 `run` 内容，设 `experience.mode: evaluate`，不加外层探索流程。运行前后会核对经验库快照。冻结计划和重放的配置方法见 [记忆驱动指南](memory-guided-exploration.md#感知与冻结计划)。

## 服务边界

| 配置项 | 职责 |
| --- | --- |
| `native_session` | 独立 Python 进程中的 Codex SDK + 本地 MCP，持久工具对话；目前 native backend 为 Codex |
| `local_policy / pi05_rlinf` | 隔离 RLinf/OpenPI 依赖，接收观测，返回动作 chunk |
| `local_adapter / sam3` | 隔离分割模型环境，通过通用 RPC 暴露 `segment` |
| `attached_benchmark` + `steppable` | 在仿真主线程执行基准控制、观测、重置与评分 |
| `codex_structured` reflection | 外层根据已保存证据提炼经验，不控制仿真 |

现有 OpenAI-compatible / Qwen structured 服务仍可用于其他角色；它们与 Codex 原生会话的压缩策略不等价。Claude/API 的原生持续会话尚未在本配置中开放。外部服务不能绕过 capability 注册直接操作机器人。


复用成功轨迹生成只读重放配置：

```bash
python -m openrsi memory freeze --run /path/to/successful-attempt \
  --task general_pickup --output runs/pickup-plan.json
```

生成可直接交给宿主的重放配置：

```bash
python - <<'PYCONFIG'
import json
from pathlib import Path
import yaml
config = yaml.safe_load(Path("openrsi/config/experiments/native_exploration_robodojo.yaml").read_text())["run"]
config["experience"]["mode"] = "evaluate"
config["experience"].pop("cell", None)
config["replay"] = {
    "task": "general_pickup",
    "plan": json.loads(Path("runs/pickup-plan.json").read_text()),
}
Path("runs/pickup-replay.yaml").write_text(yaml.safe_dump(config, sort_keys=False))
PYCONFIG
```

沿用上面的宿主命令，将 `--agent-config` 改为 `runs/pickup-replay.yaml`，并使用新的 `--results-root`。本机完整实测计划与配置另存为 `runs/rpent-parity-20261102/pickup-plan.json` 和 `runs/rpent-parity-20261102/replay.yaml`。重放复用同一 capability 执行器，`GroundedPlanAgent` 不调用规划模型。
