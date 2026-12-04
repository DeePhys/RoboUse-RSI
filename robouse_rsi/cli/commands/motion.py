import argparse
import json
from pathlib import Path

from robouse_rsi.config.documents import load_mapping
from robouse_rsi.config.evaluation.roboprobe_batch import (
    DEFAULT_MANIFEST,
    load_manifest,
)
from robouse_rsi.config.integrations.benchmark_runtime import simulator_python


def evaluate(argv=None):
    parser = argparse.ArgumentParser(
        description="Run explicit RoboProbe layouts using the RoboUse-RSI RoboDojo host."
    )
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    parser.add_argument("--mode", choices=("eef", "joint"), default="eef")
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--sim-python", default=simulator_python())
    parser.add_argument("--data-root", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--max-steps", type=int)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)
    from robouse_rsi.runtime.launch.motion_planning import run_batch

    try:
        manifest = load_mapping(args.manifest)
        policy_factories = manifest.get("policy_factories", {})
        if not isinstance(policy_factories, dict) or set(policy_factories) - {"eef", "joint"}:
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
            policy_factory=policy_factories.get(args.mode),
            memory_selector=manifest.get("memory_selector"),
            prompt_files=manifest.get("prompt_files"),
        )
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    if args.dry_run:
        print(json.dumps(result, indent=2, ensure_ascii=False))
        return 0
    return result
