# 用 LLaMA-Factory 微调 OpenRSI 对话数据

OpenRSI 导出的标准 ShareGPT 样本可以直接交给 LLaMA-Factory。训练读取独立的 `data/datasets/default/` 集合，不读取原实验日志，也不将机器人 Parquet 当作语言模型训练输入。

本次使用 `Qwen/Qwen3-VL-2B-Instruct`。数据是此前 RoboDojo `align_blocks` 实验的 21 条真实模型交互，包含锚点记忆、状态描述、图片和动作 JSON 回答；原机器人任务失败，因此本次用于验证训练链路，不代表成功示范或机器人能力提升。

## 环境与来源

- 源码：`third_party/LLaMA-Factory`，官方源码未修改。
- 独立环境：`.venvs/llamafactory`，不修改仿真或主项目环境。
- 源码、模型版本与下载地址：[finetuning-sources.json](../environment/finetuning-sources.json)。模型从 `hf-mirror.com` 无代理下载，并核对权重 SHA-256。
- 依赖输入：[llamafactory-requirements.in](../environment/llamafactory-requirements.in)；实测完整版本：[llamafactory-resolved.txt](../environment/llamafactory-resolved.txt)。

在项目根目录安装：

```bash
git clone https://github.com/hiyouga/LLaMA-Factory.git third_party/LLaMA-Factory
git -C third_party/LLaMA-Factory checkout a3e7f60ae68a9a836fd878a9745a28b62ad33881
uv venv .venvs/llamafactory --python 3.12
uv pip install --python .venvs/llamafactory/bin/python \
  --no-deps -r environment/llamafactory-resolved.txt \
  --extra-index-url https://download.pytorch.org/whl/cu128 \
  --index-strategy unsafe-best-match
uv pip check --python .venvs/llamafactory/bin/python
```

模型放在 `data/checkpoints/Qwen3-VL-2B-Instruct`。重新下载时可使用 Hugging Face CLI：

```bash
env -u HTTP_PROXY -u HTTPS_PROXY -u ALL_PROXY \
    -u http_proxy -u https_proxy -u all_proxy \
    HF_ENDPOINT=https://hf-mirror.com HF_HUB_DISABLE_XET=1 \
    .venvs/llamafactory/bin/hf download Qwen/Qwen3-VL-2B-Instruct \
    --revision 89644892e4d85e24eaac8bacfd4f463576704203 \
    --local-dir data/checkpoints/Qwen3-VL-2B-Instruct
```

## 配置与运行

配置：[qwen3_vl_2b_lora_smoke.yaml](../openrsi/config/training/qwen3_vl_2b_lora_smoke.yaml)。它选中这次实验的注册名称；换数据时修改 `dataset_dir`、`media_dir`、`dataset`，名称从集合的 `dataset_info.json` 选择。

| 设置 | 本次值 |
| --- | --- |
| 训练数据 | 全部 21 条，无抽样、无验证集拆分 |
| LoRA | rank 8、alpha 16，语言层 `q_proj` / `v_proj` |
| 可训练参数 | 1,605,632，占 0.0754% |
| 视觉编码器与投影层 | 冻结 |
| 批大小 / 梯度累积 | 1 / 1 |
| Epoch / 优化步数 | 1 / 21 |
| 学习率 / 精度 | 1e-4 / BF16 |
| 上下文上限 | 32,768 token；最长实际样本（输入+回答）25,932 token |
| 监督范围 | 只训练本轮回答，输入与历史不参与 loss |
| 图片预处理 | `image_max_pixels: 65536`；所有图片保留，原训练图片不修改 |
| 显存优化 | Gradient checkpointing、SDPA、Transformers 的 Liger fused linear cross entropy |

`use_liger_kernel` 使用 Transformers Trainer 的官方集成；只替换损失计算，不改模型结构或样本内容。长序列若生成完整词表 logits，会显著增加显存占用。此处未使用量化或修改第三方源码。

```bash
# 每次使用新的目录，避免覆盖 adapter。
training_run_dir="runs/finetune-qwen3-vl-2b-lora/$(date +%Y%m%d-%H%M%S)-s42"
mkdir -p "$training_run_dir"

# 调用真实 LLaMA-Factory 转换器，检查样本数、目标标签与截断。
HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 HF_DATASETS_OFFLINE=1 \
  .venvs/llamafactory/bin/python environment/check-finetuning.py \
  openrsi/config/training/qwen3_vl_2b_lora_smoke.yaml \
  --output "$training_run_dir" > "$training_run_dir/preflight.log" 2>&1

HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 HF_DATASETS_OFFLINE=1 \
  CUDA_VISIBLE_DEVICES=0 PYTORCH_ALLOC_CONF=expandable_segments:True \
  .venvs/llamafactory/bin/llamafactory-cli train \
  openrsi/config/training/qwen3_vl_2b_lora_smoke.yaml \
  output_dir="$training_run_dir" > "$training_run_dir/train.log" 2>&1

# 训练成功后，校验非零 LoRA 更新并重新加载做一次图文推理。
HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 \
  .venvs/llamafactory/bin/python environment/check-lora-adapter.py \
  openrsi/config/training/qwen3_vl_2b_lora_smoke.yaml "$training_run_dir" \
  > "$training_run_dir/adapter-check.log" 2>&1
```

预检会比较完整上下文与实际训练上限下的 token/label 序列；丢样本、目标为空或发生截断时直接报错。换成其他训练配置后也应重新检查。以上命令按顺序执行，前一步成功后再执行下一步。

输出中的 `adapter_model.safetensors`、`adapter_config.json` 是 LoRA 权重，需要搭配原始 Qwen 模型加载；`trainer_log.jsonl`、`train_results.json` 是训练记录，`preflight.json` 是样本检查，`adapter-verification.json` 是重新加载和生成结果。它们属于微调实验输出，训练源数据仍保存在独立集合。

## 本次实测（2026-11-04）

输出目录：[`20261104-115048-s42`](../runs/finetune-qwen3-vl-2b-lora/20261104-115048-s42/)。

| 项目 | 结果 |
| --- | --- |
| GPU | RTX 4090 24 GB |
| 优化步骤 | 21 / 21，完整 1 epoch |
| 训练耗时 | 148.35 秒 |
| 平均训练 loss | 0.230542 |
| 峰值显存 | PyTorch 已分配峰值约 12.04 GiB，不含 CUDA 保留池等开销 |
| 数值检查 | 21 步 loss / 梯度范数均有限，adapter 权重有限且 LoRA B 有非零更新 |
| 数据完整性 | 21 条样本、图片顺序和字节未改变；0 截断、0 丢弃 |
| Adapter | 约 6.2 MiB，已通过 LLaMA-Factory 重新加载并进行图文推理 |
| 推理结构 | JSON 可解析，但只返回 1 个 14 维零动作，违反要求 10 个动作的原 JSON Schema |

本次没有改变原执行约束或补齐模型动作。`adapter-verification.json` 的 `output_schema_valid: false` 记录了这一问题；所以**训练与权重读写已跑通，控制输出质量尚未达标**。单轮短训练的 loss 不能代替行为评测。

## 验证范围

所有样本来自同一条失败轨迹，上下文高度重叠，不能将其当作独立的成功演示或用随机划分得到可靠泛化指标。推理检查使用训练集中的一个输入，只验证 adapter 能加载并生成文本；机器人任务表现需要另跑未参与训练的环境轨迹。

参考：[LLaMA-Factory 官方 Qwen3-VL LoRA 示例](https://github.com/hiyouga/LLaMA-Factory/blob/a3e7f60ae68a9a836fd878a9745a28b62ad33881/examples/train_lora/qwen3vl_lora_sft.yaml)、[Qwen3-VL-2B-Instruct](https://huggingface.co/Qwen/Qwen3-VL-2B-Instruct)、[Transformers 训练内核](https://huggingface.co/docs/transformers/kernels)。
