import argparse
import json

from robouse_rsi.cli.arguments import add_policy_worker_arguments


def worker(argv=None):
    parser = argparse.ArgumentParser(description="Internal worker entry for general robot cells.")
    add_policy_worker_arguments(parser)
    args = parser.parse_args(argv)
    from robouse_rsi.config.execution.policies.robot_cells import RobotCellsConfig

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
