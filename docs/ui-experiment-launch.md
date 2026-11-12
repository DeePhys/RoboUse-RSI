# Launch and inspect experiments in the built-in UI

The dashboard remains read-only by default. Supplying a launch manifest enables
the experiment selector, start button, process status and stop button:

```bash
python -m openrsi ui ../runs --port 8765 \
  --launch-manifest openrsi/config/ui.experiments.example.json
```

Edit the manifest before use: choose the correct Python interpreter, configured
method/model/benchmark and finite total timeout. `cwd` and `log_root` are relative
to the manifest directory; command arguments are passed directly without a shell.
Optional `env` supplies environment overrides. Browser requests select only an
existing experiment ID; command lines and environment values are not exposed to
the browser. The server accepts same-origin JSON launch requests on loopback.

The provided manifest illustrates generic agent commands. An attached RoboDojo
experiment uses its simulator interpreter and the existing `serve robodojo`
command, including task/seed/layout, data/results roots, headless cameras and a
bounded `--max-steps`. Set `OPENRSI_DATASET_PYTHON` to the separate dataset
interpreter. Keep simulator assets and service dependencies in the prepared
environments. Configure fresh Playground knowledge/frozen paths for each new
exploration; Test configs must reference a completed immutable freeze.

One job runs at a time in this launcher. Runtime owns the child process and its
time budget, writes the full startup/runtime log and a job receipt, and retains
logs after failures. On Linux, stopping the job interrupts its owned process
group, allows up to 30 seconds for the leader to shut down/finalize records, then
kills remaining group members. The group is also cleaned up when its leader exits
normally; the job's final status is published only after that cleanup. Launch the
OpenRSI command directly: an additional wrapper that
creates its own process group can escape group cancellation. Stopping the launcher
server (for example, Ctrl+C in its terminal) stops its running job. Closing a browser
tab does not stop the server or its job. Stopping an ordinary read-only dashboard leaves
independently started experiments running. Windows cancellation currently covers
the immediate child; native simulation validation used Linux.

For remote use, forward the same port, for example
`ssh -L 8765:127.0.0.1:8765 5090`, then open `http://127.0.0.1:8765`.
Select a recorded experiment from the sidebar after launch. EMERGE shows its
persisted plan, current step, criteria, verification evidence and recovery stack.
EmbodiedEvo shows submissions remaining, per-scene controls remaining, cumulative
controls, resets and the last reported elapsed/remaining exploration time.
The source is the runtime's persisted state; the UI does not infer task success.

UI changes for this integration: optional configured launch controls, method
progress display and budget display. Existing four log views, media browser,
training-data readers and default read-only behavior are retained.
