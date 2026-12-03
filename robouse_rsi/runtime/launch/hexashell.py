"""HexaShell preset validation; shared process launch and records."""

from robouse_rsi.config.hexashell import HexaShellConfig
from robouse_rsi.config.shell_profiles import profile, verify_source
from robouse_rsi.execution.tools.shell_registry import Registry
from robouse_rsi.runtime.launch.code_policy import run


def run_from_options(args):
    config = HexaShellConfig.load(args.config)
    profile(config.source_root, args.task)
    return run(
        args,
        preset="hexashell",
        config=config,
        source={"edition": "preview", **verify_source(config.source_root)},
        check=lambda: {"commands": sorted(Registry(config.source_root, args.task).descriptors)},
    )
