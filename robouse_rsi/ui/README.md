# Trajectory viewer

The built-in viewer displays live and recorded episodes. For replay, failure analysis, and export, see [Inspect a failed episode and export its records](../../docs/records/inspect-episodes.md).

Running `python -m robouse_rsi ui` without a path opens the configured results root. Set `ROBOUSE_RSI_RESULTS_ROOT` to change the default. An empty directory displays a waiting prompt. A viewer URL with the `run` and `episode` query parameters opens the same trajectory.

Video playback follows control frames. Model call records provide timing and reported token usage. For interaction files larger than 8 MiB, open the full JSON in the run directory. [Recording format](../runtime/RECORDING.md)

## Remote access

Forward the server port in VS Code Remote SSH's "Port" panel, or open `http://127.0.0.1:28765` from your local machine after executing the following command.

```bash
ssh -N -L 28765:127.0.0.1:8765 user@server
```

## Launch a configured experiment

The default viewer is read-only. To load a local preset list, use `python -m robouse_rsi ui /path/to/runs --launch-manifest /path/to/experiments.json` when starting the experiment from the page. The command and its environment are defined on the server side.

| JSON field | Purpose |
| --- | --- |
| `log_root` | Save startup logs and exit status, relative paths based on the list directory |
| `experiments[].id`, `label` | Experiment identifier and optional display name |
| `cwd`, `argv` | Each experiment's working directory and command-line argument list, `argv`, are directly passed to the process |
| `env`, `timeout_seconds` | `env` optional. Timeout must be provided, in seconds, with a range greater than 0 and up to 86400. |

The launcher manages a single job. Closing the browser allows the job to continue running; stopping the UI service with a list will terminate the job it started. Experiments launched independently can be viewed in read-only UI. The embedded editor mode uses `--allow-editor-embedding` and is mutually exclusive with the list launcher.

## Code entry points

[server.py](server.py) provides local HTTP routing, file access, and media playback. It reads experiment records from [evaluation/records/](../evaluation/records/), organizes events, model dialogues, method configurations, and cross-episode results via [views/](views/), and passes them to [static/ui5/](static/ui5/) for frontend display.

When the experiment list is enabled, the CLI passes the [Experiment Launcher](../runtime/launch/experiments.py) to the server. Process startup, cancellation, and timeout handling are managed by the launcher.
