"""Latest general robot cells on the shared native policy lifecycle."""

from robouse_rsi.config.robot_cells import RobotCellsConfig, source_record
from robouse_rsi.execution.code.native.controller import NativeCodeContext
from robouse_rsi.execution.code.native.controller import run as run_policy


class RobotCellsContext(NativeCodeContext):
    config_type = RobotCellsConfig
    source_record = staticmethod(source_record)
    method_name = "hexashell_cells"


def run(environment, config_path, output, *, task, capture_only=False):
    return run_policy(
        environment,
        config_path,
        output,
        task=task,
        capture_only=capture_only,
        context_type=RobotCellsContext,
    )


def run_native(environment, config_path, output, *, task, capture_only=False):
    from robouse_rsi.runtime.hosts.native_episode import run_reported_episode

    return run_reported_episode(
        environment,
        config_path,
        output,
        task=task,
        capture_only=capture_only,
        runner=run,
        method="HexaShell cells",
    )
