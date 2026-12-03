# Select a HexaShell edition

The upstream repository keeps its earlier HexaShell Preview (TaskTools) on
`v1.0` and develops the standard general-tool harness on `main`. RoboUse-RSI keeps
their launch configurations and evaluation records separate.

- **HexaShell Preview**: `methods run hexa_shell_preview`, frozen task-specific shell
  tools at `d1a2a24`, adapted to the shared executor. Existing `hexashell --mode shell`
  invocations retain their behavior. [Preview setup](../../robouse_rsi/methods/hexa_shell_preview/README.md)
- **HexaShell standard, official**: `methods run hexa_shell_standard`, unmodified
  upstream runtime and RoboDojo adapter pinned at `761ad63`, direct model API,
  native task success verdicts. [Standard setup](../../robouse_rsi/methods/hexa_shell_standard/README.md)
- **HexaShell standard, shared adaptation**: existing `methods run hexa_shell`,
  general tools ported from `e0190dd` into the framework's common components.
  Its settings and implementation are not interchangeable with the official
  reference. [Adaptation scope](../../robouse_rsi/methods/hexa_shell/README.md)

The [machine-readable edition manifest](../provenance/hexashell-editions.json)
records full source revisions. An upstream branch name does not replace a commit
identifier. Advancing a pin requires a new run and an updated source record.

When reporting a result, retain the edition, source hash, model and reasoning
effort, Skills switch, task and layout selection, image window, turn and time
limits, simulator version and native success count. Keep valid policy failures;
record infrastructure attempts separately. Never relabel a Preview measurement as
a standard-runtime measurement after changing a method's display name.

For LIBERO-PRO, the existing 171/250 (68.4%) standard-runtime result used source
`0a2099b`, `gpt-6-astra/high`, skills off, states 0–24, 40 turns and 520 control
steps plus 10 settling steps. The official same-subset no-skills reference is
70/100 on states 10–19; its with-skills reference is 94/100 on states 20–29.
These are different state selections. The RoboCasa365 85.0% number is an upstream
with-skills paper result, 408/480, not a local rerun of current source.

The December 3 Skills-on rerun completed 248/250 (99.2%) on held-out states
20–44. Its official comparison subset, states 20–29, scored 98/100 (98.0%) versus
the upstream 94/100. It used the same `0a2099b` LIBERO adapter and frozen official
Skills, with `gpt-6-astra/high` and the same budgets as the earlier no-Skills run.
The LIBERO adapter and Skills are unchanged between that pin and `761ad63`.
See the [verified protocol and result counts](../evaluation/libero-pro.md).

Upstream: [version history](https://github.com/HexaFuture/HexaShell#-news),
[LIBERO-PRO results](https://github.com/HexaFuture/HexaShell/blob/0a2099b227019e15fe2f86cce88aeb0d0d31abe0/docs/more_results.md#liberopro),
[RoboCasa365 protocol](https://github.com/HexaFuture/HexaShell#casa-pretrain50).
