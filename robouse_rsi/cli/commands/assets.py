"""CLI command handlers for assets; no domain implementation lives here."""

from __future__ import annotations

import argparse
import os

from robouse_rsi.config.cli_defaults import command_default


def build_models_parser():
    ap = argparse.ArgumentParser(description="Command-line arguments for download models.")
    ap.add_argument("--source-address", default=os.environ.get("ROBOUSE_RSI_SOURCE_ADDRESS"))
    ap.add_argument("--workers", type=int, default=command_default("assets.models", "workers"))
    ap.add_argument(
        "--model",
        choices=["all", "pi05", "openwam"],
        default=command_default("assets.models", "model"),
    )
    return ap


def models(argv=None):
    parser = build_models_parser()
    options = parser.parse_args(argv)
    from assets.preparation.download_models import run_from_options

    return run_from_options(options)


def robodojo(argv=None):
    parser = argparse.ArgumentParser(
        description="Prepare pinned assets for the RoboDojo evaluation layout."
    )
    parser.add_argument("--task", default=command_default("assets.robodojo", "task"))
    parser.add_argument("--seed", type=int, default=command_default("assets.robodojo", "seed"))
    parser.add_argument("--layout", type=int, default=command_default("assets.robodojo", "layout"))
    options = parser.parse_args(argv)
    from assets.preparation.prepare_robodojo import prepare

    return prepare(options.task, options.seed, options.layout)


def download(argv=None):
    import json
    from pathlib import Path

    parser = argparse.ArgumentParser(
        description="Download and verify a pinned artifact manifest; proxies are off by default."
    )
    parser.add_argument("--manifest", required=True, type=Path)
    parser.add_argument("--destination", required=True, type=Path)
    parser.add_argument("--receipt", required=True, type=Path)
    parser.add_argument("--workers", type=int, default=3)
    parser.add_argument("--allow-proxy", action="store_true")
    args = parser.parse_args(argv)
    from assets.preparation.manifest import download_manifest
    from robouse_rsi.utils.paths import bundled_root

    manifest = args.manifest
    if manifest.parent == Path("assets/manifests") and not manifest.exists():
        manifest = bundled_root() / manifest
    receipts = download_manifest(
        json.loads(manifest.read_text()),
        args.destination,
        workers=args.workers,
        allow_proxy=args.allow_proxy,
    )
    args.receipt.parent.mkdir(parents=True, exist_ok=True)
    args.receipt.write_text(json.dumps(receipts, indent=2))
    print(f"Verified {len(receipts)} artifacts; receipt: {args.receipt}")


def task_pack(argv=None):
    import json
    from pathlib import Path

    parser = argparse.ArgumentParser(
        description="Prepare optional RoboUse-RSI task tools at a pinned revision."
    )
    parser.add_argument("name", choices=("robodojo-shell",))
    parser.add_argument("--destination", type=Path)
    parser.add_argument(
        "--source-repo", type=Path, help="Read a local Git snapshot before fetching"
    )
    parser.add_argument(
        "--archive", type=Path, help="Offline git archive containing the declared exports"
    )
    parser.add_argument("--allow-proxy", action="store_true")
    args = parser.parse_args(argv)
    from assets.preparation.task_packs import prepare

    print(
        json.dumps(
            prepare(
                args.name,
                destination=args.destination,
                source_repo=args.source_repo,
                archive=args.archive,
                allow_proxy=args.allow_proxy,
            ),
            indent=2,
        )
    )
    return 0
