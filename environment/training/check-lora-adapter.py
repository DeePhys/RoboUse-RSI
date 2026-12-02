"""Verify saved LoRA tensors and reload them through LLaMA-Factory for one image chat."""

import argparse
import dataclasses
import json
from pathlib import Path

import yaml


def output_schema_check(sample, response_text):
    import jsonschema

    marker = "Response constraints supplied with this request:\n"
    _, separator, constraints = sample.get("system", "").rpartition(marker)
    if not separator:
        return {"output_schema_valid": None, "output_schema_error": "No exported schema found"}
    options = json.loads(constraints)
    schema = options.get("response_format", {})
    if schema.get("type") == "json_schema":
        schema = schema["json_schema"]["schema"]
    if schema.get("type") != "object":
        return {"output_schema_valid": None, "output_schema_error": "No object schema found"}
    try:
        jsonschema.validate(json.loads(response_text), schema)
    except (ValueError, jsonschema.ValidationError) as exc:
        return {
            "output_schema_valid": False,
            "output_schema_error": getattr(exc, "message", str(exc)),
        }
    return {"output_schema_valid": True, "output_schema_error": None}


def main():
    import torch
    from llamafactory.chat import ChatModel
    from safetensors.torch import load_file

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("config", type=Path)
    parser.add_argument("adapter", type=Path)
    options = parser.parse_args()
    config = yaml.safe_load(options.config.read_text())
    weights = load_file(options.adapter / "adapter_model.safetensors")
    if not weights or not all(torch.isfinite(t).all() for t in weights.values()):
        raise ValueError("Adapter is empty or contains non-finite values")
    updates = [t for k, t in weights.items() if "lora_B" in k]
    if not updates or not any(torch.count_nonzero(t) for t in updates):
        raise ValueError("No learned LoRA B update found")
    collection = Path(config["dataset_dir"])
    registry = json.loads((collection / "dataset_info.json").read_text())
    name = config["dataset"].split(",")[0]
    samples = json.loads((collection / registry[name]["file_name"]).read_text())
    sample = samples[0]
    roles = {"human": "user", "gpt": "assistant"}
    messages = [
        {"role": roles[turn["from"]], "content": turn["value"]}
        for turn in sample["conversations"][:-1]
    ]
    model = ChatModel(
        {
            "model_name_or_path": config["model_name_or_path"],
            "adapter_name_or_path": str(options.adapter),
            "finetuning_type": "lora",
            "template": config["template"],
            "trust_remote_code": False,
            "flash_attn": "sdpa",
            "infer_dtype": "bfloat16",
            "image_max_pixels": config["image_max_pixels"],
            "image_min_pixels": config["image_min_pixels"],
        }
    )
    response = model.chat(
        messages,
        system=sample.get("system"),
        tools=sample.get("tools") or None,
        images=[str(Path(config["media_dir"]) / name) for name in sample["images"]],
        do_sample=False,
        max_new_tokens=1024,
    )[0]
    try:
        json.loads(response.response_text)
        valid_json = True
    except ValueError:
        valid_json = False
    report = {
        "adapter_tensors": len(weights),
        "adapter_parameters": sum(t.numel() for t in weights.values()),
        "lora_B_nonzero_parameters": sum(int(torch.count_nonzero(t)) for t in updates),
        "all_finite": True,
        "dataset": name,
        "sample_row": 0,
        "verification_scope": "reload and generation on a training input; not held-out task evaluation",
        "response": dataclasses.asdict(response),
        "raw_output_is_json": valid_json,
        **output_schema_check(sample, response.response_text),
    }
    (options.adapter / "adapter-verification.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2)
    )
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
