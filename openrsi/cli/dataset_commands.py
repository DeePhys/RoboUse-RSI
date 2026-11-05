"""CLI entry for recovering/finalizing primary training datasets."""

import argparse
import json
from pathlib import Path


def finalize(argv=None):
    parser = argparse.ArgumentParser(
        description="为正常结束且有有效样本的实验生成 VLM 对话和 LeRobot 数据；失败、中断及空实验跳过。"
    )
    parser.add_argument("run", type=Path)
    parser.add_argument("--worker", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--output", type=Path, help="统一训练数据目录；默认 data/datasets/default")
    args = parser.parse_args(argv)
    from openrsi.runtime.datasets.recording import finalize_training, finalize_with_runtime

    result = (finalize_training if args.worker else finalize_with_runtime)(
        args.run, dataset_root=args.output
    )
    manifest = json.loads((args.run / "manifest.json").read_text())
    print(
        json.dumps(
            {"dataset_store": manifest.get("dataset_store"), "datasets": result,
             "training_export": manifest["recording"].get("training_export")},
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0
