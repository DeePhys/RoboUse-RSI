# HexaShell Preview: frozen task tools

`hexa_shell_preview` identifies the earlier `v1.0` task-specific shell tools at
`d1a2a24dc4c528a652b359fd689398530ef941d8`. The reconstructed shell executor runs
inside RoboUse-RSI. It does not claim to reproduce the original private agent or
tool-evolution process.

```bash
robouse-rsi methods run hexa_shell_preview --dry-run
robouse-rsi assets task-pack --help
robouse-rsi hexashell --mode shell --config /absolute/path/preview.yaml \
  --task stack_bowls --variant random --seed 0 --layout 5
```

Prepare the optional `robodojo-shell` task pack with the assets command, then copy
the [Preview configuration](../../config/references/hexashell_preview.yaml) and
set `source_root` to that pack. The package requires Codex CLI, bubblewrap, a
working RoboDojo environment and scene assets. Its historical model configuration
is `gpt-6-astra/medium`, with a 7,200-second budget and reference notes enabled.

The explicit `--mode shell` command remains compatible. New reports should name
this edition **HexaShell Preview**, retaining the original run settings and
source receipt. Use [the standard reference](../hexa_shell_standard/README.md)
for the official task-agnostic Python-cell harness. [All editions](../../../docs/hexashell-editions.md)
