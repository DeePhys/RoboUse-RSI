"""Internal worker entry for general robot cells."""

import argparse
import json
from pathlib import Path


def worker(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--fd", type=int)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--capture-only", action="store_true")
    args = parser.parse_args(argv)
    from robouse_rsi.config.robot_cells import RobotCellsConfig

    if args.check:
        from robouse_rsi.execution.code.cells.episode import check_dependencies

        RobotCellsConfig.load(args.config)
        print(json.dumps(check_dependencies()))
        return 0
    if args.fd is None or args.output is None:
        parser.error("--fd and --output are required")
    from robouse_rsi.execution.code.cells.episode import play
    from robouse_rsi.execution.code.native.worker import serve

    return serve(
        args.config,
        args.fd,
        args.output,
        capture_only=args.capture_only,
        config_type=RobotCellsConfig,
        episode_runner=play,
    )
