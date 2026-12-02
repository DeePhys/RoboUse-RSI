"""Allocate readable, collision-safe experiment/run directories."""

from datetime import datetime
from pathlib import Path
from uuid import uuid4

from robouse_rsi.config.experiment import experiment_identity, validate_experiment
from robouse_rsi.config.paths import results_root


def run_directory(identity, root=None, *, dry_run=False, now=None):
    validate_experiment({"name": identity["name"]})
    seed = identity.get("seed")
    stamp = (now or datetime.now().astimezone()).strftime("%Y%m%d-%H%M%S")
    label = f"{stamp}-s{seed}" if seed is not None else stamp
    parent = Path(root).expanduser().resolve() if root is not None else results_root()
    parent = parent / identity["name"]
    candidate = parent / label
    while True:
        if dry_run:
            if not candidate.exists() and not candidate.is_symlink():
                return candidate
        else:
            try:
                candidate.mkdir(parents=True, exist_ok=False)
                return candidate
            except FileExistsError:
                if not candidate.exists() and not candidate.is_symlink():
                    raise  # An ancestor is a file, not a collision on this run.
        candidate = parent / f"{label}-{uuid4().hex[:6]}"


def configured_output(config, args):
    """Explicit --output stays exact; automatic paths use experiment identity."""
    if getattr(args, "experiment_name", None):
        config["experiment"] = {**config.get("experiment", {}), "name": args.experiment_name}
    identity = experiment_identity(config)
    explicit = getattr(args, "output", None)
    if explicit is not None:
        return Path(explicit).expanduser().resolve()
    return run_directory(
        identity, getattr(args, "results_root", None), dry_run=getattr(args, "dry_run", False)
    )
