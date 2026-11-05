"""Isolate and restore simulator launch arguments."""

import sys
from contextlib import contextmanager


def disable_hang_dialog(arguments):
    """Pass the watchdog setting through the benchmark Kit argument parser."""
    setting = "--/app/hangDetector/enabled=false"
    arguments = list(arguments)
    # Preserve an explicit user choice in Kit arguments.
    if any("--/app/hangDetector/enabled" in argument for argument in arguments):
        return arguments
    for index, argument in enumerate(arguments):
        if argument == "--kit_args" and index + 1 < len(arguments):
            arguments[index : index + 2] = ["--kit_args=" + arguments[index + 1] + " " + setting]
            return arguments
        if argument.startswith("--kit_args="):
            arguments[index] = argument + " " + setting
            return arguments
    arguments.append("--kit_args=" + setting)
    return arguments


@contextmanager
def isolated_kit_arguments():
    """Keep business CLI flags out of Kit's second native argument parser.

    AppLauncher already carries resolved settings and expands its kit_args.
    Restore process argv even when simulation startup raises.
    """
    previous = sys.argv[:]
    sys.argv = [previous[0]] + [flag for flag in ("--info", "--verbose") if flag in previous]
    try:
        yield
    finally:
        sys.argv = previous
