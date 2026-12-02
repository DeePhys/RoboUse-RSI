"""Decode the released robo argument protocol without starting a CLI parser.

The frozen TOOL descriptors use scalar positional arguments and long options,
with types, defaults, choices and required flags. No shell text is evaluated.
"""

import math


def parse_command(argv, commands):
    if not isinstance(argv, list) or not all(isinstance(v, str) for v in argv):
        raise ValueError("argv must be a list of strings")
    argv = argv[1:] if argv and argv[0] == "robo" else argv
    if not argv or argv[0] not in commands:
        raise ValueError("Unknown robo command; use robo --help")
    name, *tokens = argv
    specs = commands[name].get("args", [])
    positions = [arg for arg in specs if arg.get("positional")]
    options = {"--" + arg["name"]: arg for arg in specs if not arg.get("positional")}
    values = {}
    index = 0
    positional = 0
    while index < len(tokens):
        token = tokens[index]
        if token.startswith("--"):
            option, separator, value = token.partition("=")
            if option not in options:
                raise ValueError(f"Unknown option {option}")
            spec = options[option]
            if not separator:
                index += 1
                if index == len(tokens) or tokens[index].startswith("--"):
                    raise ValueError(f"Missing value for {option}")
                value = tokens[index]
        else:
            if positional == len(positions):
                raise ValueError(f"Unexpected positional argument: {token}")
            spec, value = positions[positional], token
            positional += 1
        key = spec["name"].replace("-", "_")
        if key in values:
            raise ValueError(f"Duplicate argument: {spec['name']}")
        converter = {"str": str, "int": int, "float": float}[spec.get("type", "str")]
        value = converter(value)
        if isinstance(value, float) and not math.isfinite(value):
            raise ValueError("All numeric arguments must be finite")
        if "choices" in spec and value not in spec["choices"]:
            raise ValueError(f"Invalid {spec['name']}: choose from {spec['choices']}")
        values[key] = value
        index += 1
    for spec in specs:
        key = spec["name"].replace("-", "_")
        if key not in values:
            if spec.get("positional") or spec.get("required"):
                raise ValueError(f"Missing argument: {spec['name']}")
            values[key] = spec.get("default")
    return name, values


def base_commands():
    arm = {"name": "arm", "positional": True, "choices": ["left", "right"]}
    commands = {name: {"name": name, "budget": False} for name in ("obs", "status", "done")}
    arguments = {
        "move": [arm, *({"name": "d" + a, "type": "float", "default": 0.0} for a in "xyz")],
        "rotate": [
            arm,
            *({"name": a, "type": "float", "default": 0.0} for a in ("roll", "pitch", "yaw")),
            {"name": "frame", "choices": ["world", "tool"], "default": "world"},
        ],
        "point": [
            arm,
            {"name": "preset", "positional": True, "choices": ["down", "forward", "down45"]},
            {"name": "open", "choices": ["x", "y", "z"], "required": True},
        ],
        "gripper": [arm, {"name": "value", "positional": True}],
        "home": [{**arm, "choices": ["left", "right", "both"]}],
        "wait": [{"name": "sec", "positional": True, "type": "float"}],
    }
    commands.update(
        {name: {"name": name, "budget": True, "args": args} for name, args in arguments.items()}
    )
    return commands
