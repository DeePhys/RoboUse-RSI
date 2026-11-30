"""Launch the current HexaShell preset through RoboUse-RSI's shared host."""

from robouse_rsi.config.robot_cells import RobotCellsConfig, source_record
from robouse_rsi.runtime.launch.code_policy import run
from robouse_rsi.runtime.launch.pyrualean import check_policy


def run_from_options(args):
    config = RobotCellsConfig.load(args.config)
    return run(
        args,
        preset="robot_cells",
        config=config,
        source=source_record(),
        check=lambda: check_policy(args.config.resolve(), config),
    )
