import argparse
import json
from pathlib import Path


def finalize(argv=None):
    parser = argparse.ArgumentParser(
        description="Export recorded conversations in ShareGPT format and executed trajectories in LeRobot format."
    )
    parser.add_argument("run", type=Path)
    parser.add_argument("--worker", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument(
        "--output",
        type=Path,
        help="Destination dataset directory (default: the configured dataset root).",
    )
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
