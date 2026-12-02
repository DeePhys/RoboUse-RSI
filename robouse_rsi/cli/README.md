# Command-line interface

Install and use `robouse-rsi`. The same Python environment can also be invoked via `python -m robouse_rsi`. First, run `robouse-rsi --help`, or add `--help` after a specific subcommand to view the parameters.

| Task | Command |
| --- | --- |
| Discover methods, check final configuration | `robouse-rsi methods list`, `robouse-rsi methods run robo_icl --dry-run` |
| Copy methods to modify prompts or components | `robouse-rsi methods create my_method --from robo_icl` |
| Use explicit experimental configurations | `robouse-rsi methods run --config /path/to/settings.yaml` |
| Save and replay a set of CLI arguments | `robouse-rsi launch --config /path/to/launch.yaml --dry-run` |
| Connect to a simulator or model service | `robouse-rsi serve robodojo --help`, `robouse-rsi serve policy --help` |
| Playback experiments or organize training samples | `robouse-rsi ui /path/to/run`, `robouse-rsi datasets finalize /path/to/run` |

`methods run --dry-run` parses the methods and components, and `launch --dry-run` expands the commands to be executed. Before running the actual task, prepare the interpreter, assets, and services according to the benchmark, and after execution, check the native score and execution records in the run directory. [Method Configuration](../methods/README.md) · [Launch Configuration](../recipes/launch/README.md) · [Trajectory Viewer](../ui/README.md) · [Data Export](../runtime/DATASETS.md)

## Code entry points

[main.py](main.py) maps command names to handlers in the [commands/](commands/) directory. When adding subcommands, define parameters and handlers in the module corresponding to the topic, then register the routes. The entry point for running methods is in [commands/run.py](commands/run.py), and the entry point for managing method definitions is in [commands/methods.py](commands/methods.py).

[dispatch.py](dispatch.py) handles early command syntax. The top-level `tool_worker`, `roboscope_bridge`, and `roboscope_policy` are standalone process entry points that can be started independently with `python -m`. [scripts/](scripts/) provides shell startup scripts.
