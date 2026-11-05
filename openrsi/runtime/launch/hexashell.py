"""HexaShell preset validation; shared process launch and records."""

import os

from openrsi.components.tools.shell_registry import Registry
from openrsi.config.hexashell import HexaShellConfig
from openrsi.config.shell_profiles import profile, verify_source
from openrsi.runtime.launch.code_policy import run


def run_from_options(args):
    config = HexaShellConfig.load(args.config)
    profile(config.source_root, args.task)
    for name in ("HEXASHELL_JOINT_SPEED", "HEXASHELL_JOINT_ACCEL"):
        if name in os.environ:
            raise ValueError(f"Unset {name} for reference timing")
    return run(
        args,
        preset="hexashell",
        config=config,
        source=verify_source(config.source_root),
        check=lambda: {"commands": sorted(Registry(config.source_root, args.task).descriptors)},
    )
