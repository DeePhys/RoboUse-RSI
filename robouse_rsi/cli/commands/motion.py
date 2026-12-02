"""Native RoboProbe evaluation commands."""

import argparse
import json
from pathlib import Path


def evaluate(argv=None):
    from robouse_rsi.config.documents import load_mapping
    from robouse_rsi.config.motion_batch import DEFAULT_MANIFEST, load_manifest
    from robouse_rsi.runtime.launch.motion_planning import run_batch

    parser = argparse.ArgumentParser(
        description="Run explicit RoboProbe layouts using the RoboUse-RSI RoboDojo host."
    )
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    parser.add_argument("--mode", choices=("eef", "joint"), default="eef")
    parser.add_argument("--seed", type=int, default=0)
    from robouse_rsi.config.benchmark_runtime import simulator_python

    parser.add_argument("--sim-python", default=simulator_python())
    parser.add_argument("--data-root", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--max-steps", type=int)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)
    try:
        manifest = load_mapping(args.manifest)
        factories = manifest.get("policy_factories", {})
        if not isinstance(factories, dict) or set(factories) - {"eef", "joint"}:
            raise ValueError("policy_factories supports eef and joint")
        result = run_batch(
            load_manifest(args.manifest),
            python=args.sim_python,
            data_root=args.data_root,
            output=args.output,
            mode=args.mode,
            seed=args.seed,
            max_steps=args.max_steps,
            dry_run=args.dry_run,
            policy_factory=factories.get(args.mode),
            memory_selector=manifest.get("memory_selector"),
            prompt_files=manifest.get("prompt_files"),
        )
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    if args.dry_run:
        print(json.dumps(result, indent=2, ensure_ascii=False))
        return 0
    return result
