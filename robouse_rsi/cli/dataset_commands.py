"""CLI entry for recovering/finalizing primary training datasets."""

import argparse
import json
from pathlib import Path


def finalize(argv=None):
    parser = argparse.ArgumentParser(
        description="生成模型蒸馏对话、原任务 LeRobot 与模型指令 LeRobot；失败或中断时保留完整执行 chunk；无有效片段则跳过。"
    )
    parser.add_argument("run", type=Path)
    parser.add_argument("--worker", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--output", type=Path, help="统一训练数据目录；默认 data/datasets/default")
    args = parser.parse_args(argv)
    from robouse_rsi.runtime.datasets.recording import finalize_training, finalize_with_runtime

    result = (finalize_training if args.worker else finalize_with_runtime)(
        args.run, dataset_root=args.output
    )
    manifest = json.loads((args.run / "manifest.json").read_text())
    print(
        json.dumps(
            {
                "dataset_store": manifest.get("dataset_store"),
                "datasets": result,
                "training_export": manifest["recording"].get("training_export"),
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0
