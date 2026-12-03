"""Internal no-model simulator worker for the official LIBERO-PRO references."""

import argparse
from pathlib import Path


def run(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--method", choices=("pyrualean", "hexashell"), required=True)
    parser.add_argument("--task", type=int, required=True)
    parser.add_argument("--seed", type=int, required=True)
    parser.add_argument("--gpu", type=int, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--sim-python", type=Path)
    parser.add_argument("--sim-env", type=Path)
    args = parser.parse_args(argv)
    from robouse_rsi.runtime.launch.libero_reference_smoke import run as smoke

    smoke(args)
    return 0
