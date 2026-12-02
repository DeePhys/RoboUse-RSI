"""Run the optional shared RoboScope reference-policy server."""

import argparse
import json
import os
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", required=True, type=Path)
    parser.add_argument("--socket", default=os.environ.get("ROBOSCOPE_INFERENCE_SOCKET"))
    parser.add_argument(
        "--load", action="store_true", help="Initialize the model without a Kit controller"
    )
    args = parser.parse_args()
    if not args.socket:
        parser.error("--socket or ROBOSCOPE_INFERENCE_SOCKET is required")

    from robouse_rsi.integrations.roboscope.policy import serve_policy

    serve_policy(json.loads(args.config.read_text()), args.socket, preload=args.load)


if __name__ == "__main__":
    main()
