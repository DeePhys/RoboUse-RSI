"""PyRUA-Lean preset on the shared native code-policy controller."""

from robouse_rsi.config.pyrualean import PyRUALeanConfig
from robouse_rsi.config.python_cells_source import verify_source
from robouse_rsi.execution.code.native.controller import NativeCodeContext
from robouse_rsi.execution.code.native.controller import run as run_policy


class PyRUALeanContext(NativeCodeContext):
    config_type = PyRUALeanConfig
    source_record = staticmethod(verify_source)
    method_name = "pyrualean"


def run(environment, config_path, output, *, task, capture_only=False):
    return run_policy(
        environment,
        config_path,
        output,
        task=task,
        capture_only=capture_only,
        context_type=PyRUALeanContext,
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
        method="PyRUA-Lean",
    )
