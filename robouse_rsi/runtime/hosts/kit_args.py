"""Isolate and restore simulator launch arguments."""

import sys
from contextlib import contextmanager


def normalize_native_arguments(arguments, parser):
    """Accept launch-recipe hyphens for IsaacLab's underscore-only flags.

    Preserve registered spellings and values; only map a complete option name
    (including the name before ``=``) when the parser has no hyphen alias.
    """
    registered = parser._option_string_actions
    aliases = {
        name.replace("_", "-"): name
        for name in registered
        if name.startswith("--") and "_" in name and name.replace("_", "-") not in registered
    }
    normalized = []
    for argument in arguments:
        name, separator, value = argument.partition("=")
        normalized.append(aliases.get(name, name) + separator + value)
    return normalized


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
