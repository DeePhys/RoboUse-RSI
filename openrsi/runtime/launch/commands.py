"""Launch retained shell deployment adapters from Python workflows."""

import os

from openrsi.runtime.launch.processes import run_process
from openrsi.utils.paths import PROJECT_ROOT


def launch_environment(environment=None):
    result = dict(os.environ if environment is None else environment)
    result["PYTHONPATH"] = os.pathsep.join(
        filter(None, (str(PROJECT_ROOT), result.get("PYTHONPATH")))
    )
    return result


def run_legacy(method, arguments, *, environment=None):
    return run_process(
        ["bash", str(PROJECT_ROOT / "openrsi/runtime/launch/supervision.sh"), method, *arguments],
        cwd=PROJECT_ROOT,
        env=launch_environment(environment),
    )


def exec_environment(arguments):
    # Replace the wrapper so the caller's child PID remains the simulator service PID.
    os.execvpe(
        "bash",
        ["bash", str(PROJECT_ROOT / "openrsi/runtime/launch/environment.sh"), *arguments],
        launch_environment(),
    )
