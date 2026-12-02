"""Select callable robot APIs and describe their actual Python signatures."""

import inspect

from robouse_rsi.execution.tools.robot_cells import Robot

PUBLIC = tuple(
    name for name, value in vars(Robot).items() if not name.startswith("_") and callable(value)
)


def select_api(names=None):
    if names is None:
        return PUBLIC
    if not isinstance(names, (list, tuple)) or any(not isinstance(name, str) for name in names):
        raise ValueError("robot_api must be a list of registered API names")
    if len(set(names)) != len(names) or set(names) - set(PUBLIC):
        raise ValueError("robot_api contains duplicate or unregistered API names")
    return tuple(names)


def describe_api(names=None):
    sections = ["## Enabled robot API", "Only these robot calls are enabled for this run."]
    for name in select_api(names):
        method = getattr(Robot, name)
        signature = inspect.signature(method)
        signature = signature.replace(parameters=list(signature.parameters.values())[1:])
        sections.append(f"### robot.{name}{signature}\n\n{inspect.getdoc(method) or ''}")
    if not select_api(names):
        sections.append("No robot calls are enabled.")
    return "\n\n".join(sections)
