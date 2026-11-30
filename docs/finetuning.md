# 用 LLaMA-Factory 微调 RoboUse-RSI 对话数据

RoboUse-RSI 导出的标准 ShareGPT 样本可以直接交给 LLaMA-Factory。训练读取独立的 `data/datasets/default/` 集合，不读取原实验日志，也不将机器人 Parquet 当作语言模型训练输入。

本文以 `Qwen/Qwen3-VL-2B-Instruct` 的 LoRA 配置为例。先按 [训练数据指南](../robouse_rsi/runtime/DATASETS.md) 导出自己的集合；是否保留失败轨迹、如何划分训练与验证集，由实验目标决定。

## 环境与来源

- 源码：`third_party/LLaMA-Factory`，官方源码未修改。
- 独立环境：`.venvs/llamafactory`，不修改仿真或主项目环境。
- 源码、模型版本与下载地址：[finetuning-sources.json](../environment/sources/finetuning-sources.json)。模型从 `hf-mirror.com` 无代理下载，并核对权重 SHA-256。
- 依赖输入：[llamafactory-requirements.in](../environment/training/llamafactory-requirements.in)；锁定版本：[llamafactory-resolved.txt](../environment/training/llamafactory-resolved.txt)。

在项目根目录安装：

```bash
git clone https://github.com/hiyouga/LLaMA-Factory.git third_party/LLaMA-Factory
git -C third_party/LLaMA-Factory checkout a3e7f60ae68a9a836fd878a9745a28b62ad33881
uv venv .venvs/llamafactory --python 3.12
uv pip install --python .venvs/llamafactory/bin/python \
  --no-deps -r environment/training/llamafactory-resolved.txt \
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

先复制 [训练配置](../robouse_rsi/recipes/training/qwen3_vl_2b_lora_smoke.yaml) 为 `runs/finetuning.yaml`，路径仍按项目根目录使用。此文件中的数据集名称是示例，必须替换为当前集合 `dataset_info.json` 中的注册名。

| 配置项 | 修改内容 |
| --- | --- |
| `model_name_or_path` | 已下载基础模型的位置 |
| `dataset_dir`、`media_dir`、`dataset` | 导出集合、媒体路径和数据集注册名 |
| `cutoff_len`、`image_max_pixels` | 上下文和图像预算，需重新检查截断 |
| `lora_rank`、`lora_alpha`、`lora_target` | 可训练适配器范围 |
| `num_train_epochs`、学习率、批大小 | 根据数据规模设置训练预算 |

示例冻结视觉编码器与投影层，只监督本轮回答；历史上下文用于输入，不应变成重复训练目标。以下命令使用修改后的配置。

`use_liger_kernel` 使用 Transformers Trainer 的官方集成；只替换损失计算，不改模型结构或样本内容。长序列若生成完整词表 logits，会显著增加显存占用。此处未使用量化或修改第三方源码。

```bash
# 每次使用新的目录，避免覆盖 adapter。
training_run_dir="runs/finetune-qwen3-vl-2b-lora/$(date +%Y%m%d-%H%M%S)-s42"
mkdir -p "$training_run_dir"

# 调用真实 LLaMA-Factory 转换器，检查样本数、目标标签与截断。
HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 HF_DATASETS_OFFLINE=1 \
  .venvs/llamafactory/bin/python environment/training/check-finetuning.py \
  runs/finetuning.yaml \
  --output "$training_run_dir" > "$training_run_dir/preflight.log" 2>&1

HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 HF_DATASETS_OFFLINE=1 \
  CUDA_VISIBLE_DEVICES=0 PYTORCH_ALLOC_CONF=expandable_segments:True \
  .venvs/llamafactory/bin/llamafactory-cli train \
  runs/finetuning.yaml \
  output_dir="$training_run_dir" > "$training_run_dir/train.log" 2>&1

# 训练成功后，校验非零 LoRA 更新并重新加载做一次图文推理。
HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 \
  .venvs/llamafactory/bin/python environment/training/check-lora-adapter.py \
  runs/finetuning.yaml "$training_run_dir" \
  > "$training_run_dir/adapter-check.log" 2>&1
```

预检会比较完整上下文与实际训练上限下的 token/label 序列；丢样本、目标为空或发生截断时直接报错。换成其他训练配置后也应重新检查。以上命令按顺序执行，前一步成功后再执行下一步。

输出中的 `adapter_model.safetensors`、`adapter_config.json` 是 LoRA 权重，需要搭配原始 Qwen 模型加载；`trainer_log.jsonl`、`train_results.json` 是训练记录，`preflight.json` 是样本检查，`adapter-verification.json` 是重新加载和生成结果。它们属于微调实验输出，训练源数据仍保存在独立集合。


## 验证模型效果

预检和 adapter 重载证明数据与训练链路可用，不证明机器人控制能力提高。还应检查输出动作 Schema、工具参数和预算，再在未参与训练的任务或场景中执行。

同一轨迹的多个对话上下文高度重叠。应按源运行或任务划分数据，避免把相邻轮次随机分入训练和验证集。报告任务结果与调用成本，不以训练 loss 代替闭环评测。

参考：[LLaMA-Factory 官方 LoRA 示例](https://github.com/hiyouga/LLaMA-Factory/blob/a3e7f60ae68a9a836fd878a9745a28b62ad33881/examples/train_lora/qwen3vl_lora_sft.yaml)。
