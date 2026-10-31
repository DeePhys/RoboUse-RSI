"""CLI command handlers for assets; no domain implementation lives here."""

from __future__ import annotations

import argparse
import os

from openrsi.config.cli_defaults import command_default


def build_models_parser():
    ap = argparse.ArgumentParser(description="Command-line arguments for download models.")
    ap.add_argument("--source-address", default=os.environ.get("OPENRSI_SOURCE_ADDRESS"))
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
    from openrsi.assets.download_models import run_from_options

    return run_from_options(options)


def robodojo(argv=None):
    parser = argparse.ArgumentParser(
        description="Prepare pinned assets for the RoboDojo evaluation layout."
    )
    parser.add_argument("--task", default=command_default("assets.robodojo", "task"))
    parser.add_argument("--seed", type=int, default=command_default("assets.robodojo", "seed"))
    parser.add_argument("--layout", type=int, default=command_default("assets.robodojo", "layout"))
    options = parser.parse_args(argv)
    from openrsi.assets.prepare_robodojo import prepare

    return prepare(options.task, options.seed, options.layout)
