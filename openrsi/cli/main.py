"""OpenRSI top-level command routing."""

from __future__ import annotations

import argparse

from openrsi.runtime.main import run


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("method", choices=("run", "policy", "judge", "summary"))
    parser.add_argument("arguments", nargs=argparse.REMAINDER)
    args = parser.parse_args(argv)
    return run(args.method, args.arguments)


if __name__ == "__main__":
    raise SystemExit(main())
