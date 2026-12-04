"""Expose one RoboScope episode through the existing HTTP policy protocol."""

import argparse


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--socket", required=True)
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--task", default="robouse_rsi")
    parser.add_argument("--timeout", type=float, default=900)
    args = parser.parse_args()

    from robouse_rsi.integrations.roboscope.bridge import serve_bridge

    serve_bridge(args.socket, args.port, seed=args.seed, task=args.task, timeout=args.timeout)


if __name__ == "__main__":
    main()
