"""Launch the current HexaShell preset through OpenRSI's shared host."""

from openrsi.config.robot_cells import RobotCellsConfig, source_record
from openrsi.runtime.launch.code_policy import run
from openrsi.runtime.launch.pyrualean import check_policy


def run_from_options(args):
    config = RobotCellsConfig.load(args.config)
    return run(
        args,
        preset="robot_cells",
        config=config,
        source=source_record(),
        check=lambda: check_policy(args.config.resolve(), config),
    )
