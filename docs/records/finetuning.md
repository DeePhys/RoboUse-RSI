# Fine-tune on RoboUse-RSI conversations with LLaMA-Factory

During fine-tuning of a vision-language model with LLaMA-Factory, the multimodal ShareGPT dialog exported from `data/datasets/default/` is selected. Robot actions and observations are saved as LeRobot trajectories for policy training.

This document uses the LoRA configuration for `Qwen/Qwen3-VL-2B-Instruct` as an example. First, export your own dataset according to the [dataset export guide](../../robouse_rsi/runtime/DATASETS.md); whether to retain failed trajectories and how to split the training and validation sets are determined by experimental objectives.

## Environment and dependencies

- Source: `third_party/LLaMA-Factory`, official source code has not been modified.
- Independent environment: `.venvs/llamafactory`, do not modify the simulation or main project environment.
- Source code, model version, and download URL: [finetuning-sources.json](../../environment/sources/finetuning-sources.json). The model is downloaded from `hf-mirror.com` without a proxy, and the weights are verified using SHA-256.
- Dependencies: [llamafactory-requirements.in](../../environment/training/llamafactory-requirements.in); Locked version: [llamafactory-resolved.txt](../../environment/training/llamafactory-resolved.txt).

Install in the project root directory:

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

The model is located at `data/checkpoints/Qwen3-VL-2B-Instruct`. When downloading again, you can use the Hugging Face CLI:

```bash
env -u HTTP_PROXY -u HTTPS_PROXY -u ALL_PROXY \
    -u http_proxy -u https_proxy -u all_proxy \
    HF_ENDPOINT=https://hf-mirror.com HF_HUB_DISABLE_XET=1 \
    .venvs/llamafactory/bin/hf download Qwen/Qwen3-VL-2B-Instruct \
    --revision 89644892e4d85e24eaac8bacfd4f463576704203 \
    --local-dir data/checkpoints/Qwen3-VL-2B-Instruct
```

## Configure and run training

First, copy [Training Configuration](../../robouse_rsi/recipes/training/qwen3_vl_2b_lora_smoke.yaml) to `runs/finetuning.yaml`, keeping the path as the project root directory. The dataset name in this file is an example and must be replaced with the registered name from `dataset_info.json`.

| Configuration Options | Modify the content |
| --- | --- |
| `model_name_or_path` | Location of the downloaded base model |
| `dataset_dir`, `media_dir`, `dataset` | Export collection, media path, and dataset registration name |
| `cutoff_len`, `image_max_pixels` | Context and image budget, need to be rechecked for truncation |
| `lora_rank`, `lora_alpha`, `lora_target` | Trained Adapter Range |
| `num_train_epochs`, learning_rate, batch_size | Set training budget based on data scale |

Example: Freeze visual encoder and projection layer, supervise only this round's response; use historical context as input, do not treat it as a repeated training objective. The following command uses the modified configuration.

`use_liger_kernel` uses the official integration of Transformers Trainer; it only replaces the loss computation without modifying the model architecture or sample content. For long sequences, generating a complete vocabulary logits will significantly increase memory usage. This implementation does not use quantization or modify third-party source code.

```bash
# Use a new directory for each run to preserve previous adapters.
training_run_dir="runs/finetune-qwen3-vl-2b-lora/$(date +%Y%m%d-%H%M%S)-s42"
mkdir -p "$training_run_dir"

# Check sample counts, target labels, and truncation with the LLaMA-Factory converter.
HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 HF_DATASETS_OFFLINE=1 \
  .venvs/llamafactory/bin/python environment/training/check-finetuning.py \
  runs/finetuning.yaml \
  --output "$training_run_dir" > "$training_run_dir/preflight.log" 2>&1

HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 HF_DATASETS_OFFLINE=1 \
  CUDA_VISIBLE_DEVICES=0 PYTORCH_ALLOC_CONF=expandable_segments:True \
  .venvs/llamafactory/bin/llamafactory-cli train \
  runs/finetuning.yaml \
  output_dir="$training_run_dir" > "$training_run_dir/train.log" 2>&1

# After training, verify the LoRA update and reload the adapter for a multimodal inference call.
HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 \
  .venvs/llamafactory/bin/python environment/training/check-lora-adapter.py \
  runs/finetuning.yaml "$training_run_dir" \
  > "$training_run_dir/adapter-check.log" 2>&1
```

Pre-checks the complete context and the actual training limit for token/label sequences; immediately reports an error when samples are discarded, targets are empty, or truncation occurs. After each command, re-check the configuration; execute commands sequentially, ensuring the previous step succeeds before proceeding to the next.

The files `adapter_model.safetensors` and `adapter_config.json` are LoRA weights that must be paired with the original Qwen model for loading; `trainer_log.jsonl` and `train_results.json` are training logs and results, `preflight.json` is a sample check, and `adapter-verification.json` is for re-loading and generating results. These are outputs of the fine-tuning experiment, while the training source data remains stored in an independent set.


## Evaluate the fine-tuned model

First, review the generated results in `adapter-verification.json` after reloading, to confirm that the model's output adheres to the action format, tool parameters, and budget constraints. To evaluate control capability, run the base model and the fine-tuned model separately on tasks or layouts not involved in training, and compare the original success rate with the invocation cost.

Run training and validation sets separately from the source, or split by task. Adjacent iterations within the same trajectory share a large amount of historical context, and random splitting can result in identical input segments appearing on both sides.

Reference: [LLaMA-Factory Official LoRA Example](https://github.com/hiyouga/LLaMA-Factory/blob/a3e7f60ae68a9a836fd878a9745a28b62ad33881/examples/train_lora/qwen3vl_lora_sft.yaml).
