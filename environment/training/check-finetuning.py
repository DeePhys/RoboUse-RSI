"""Check every LLaMA-Factory SFT sample before launching the configured training.

Run with the isolated LLaMA-Factory interpreter from the RoboUse-RSI root. This uses
its real converter/tokenizer and compares finite-cutoff inputs with an uncut view.
"""

import argparse
import copy
import json
from pathlib import Path

import yaml


def main():
    from llamafactory.data import get_dataset, get_template_and_fix_tokenizer
    from llamafactory.hparams import get_train_args
    from llamafactory.model import load_tokenizer

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("config", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    options = parser.parse_args()
    config = yaml.safe_load(options.config.read_text())
    config["output_dir"] = str(options.output)
    model, data, training, _, _ = get_train_args(config)
    module = load_tokenizer(model)
    template = get_template_and_fix_tokenizer(module["tokenizer"], data)
    unlimited = copy.deepcopy(data)
    unlimited.cutoff_len = max(131072, data.cutoff_len * 2)
    unlimited.overwrite_cache = True
    original = get_dataset(template, model, unlimited, training, stage="sft", **module)[
        "train_dataset"
    ]
    actual = get_dataset(template, model, data, training, stage="sft", **module)["train_dataset"]
    registry = json.loads((Path(data.dataset_dir) / "dataset_info.json").read_text())
    expected = sum(
        len(json.loads((Path(data.dataset_dir) / registry[name]["file_name"]).read_text()))
        for name in data.dataset
    )
    if len(original) != expected or len(actual) != expected:
        raise ValueError("LLaMA-Factory dropped samples; inspect the conversion log")
    rows = []
    for index, (full, item) in enumerate(zip(original, actual, strict=True)):
        targets = sum(token != -100 for token in item["labels"])
        if (
            not targets
            or full["input_ids"] != item["input_ids"]
            or full["labels"] != item["labels"]
        ):
            raise ValueError(f"Sample {index} was truncated or has no training target")
        rows.append(
            {
                "row": index,
                "tokens": len(item["input_ids"]),
                "target_tokens": targets,
                "images": len(item["images"] or []),
            }
        )
    report = {
        "samples": len(rows),
        "max_tokens": max(r["tokens"] for r in rows),
        "min_tokens": min(r["tokens"] for r in rows),
        "cutoff_len": data.cutoff_len,
        "image_max_pixels": model.image_max_pixels,
        "truncated_samples": 0,
        "rows": rows,
    }
    options.output.mkdir(parents=True, exist_ok=True)
    (options.output / "preflight.json").write_text(json.dumps(report, indent=2))
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
