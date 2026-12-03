# HexaShell standard: official runtime

`hexa_shell_standard` launches the unmodified official Python-cell runtime and its
RoboDojo adapter at commit `761ad63a0a798a090ec1dd6ecd58ba64def9ffb9`. It uses the
OpenAI-compatible API directly. Native RoboDojo success determines the result.

```bash
robouse-rsi methods run hexa_shell_standard --dry-run
robouse-rsi hexashell-standard --action prepare
robouse-rsi hexashell-standard --config /absolute/path/reference.yaml \
  --task stack_bowls --variant random --seed 0 --layout 5 --output runs/standard-001
```

Use separate policy and simulator environments. RoboDojo must provide its public
task Description and Scoring in observations (`fbfbbcb` or later). Configure their executable paths,
the RoboDojo source root, endpoint and SAM3 URL in a copy of the
[reference configuration](configs/reference.yaml).
Credentials are read from the named environment variable. The launcher passes them
to the official host; the official sandbox receives no credential.

The official adapter must be linked at
`<robodojo_root>/XPolicyLab/policy/HexaShell` from
`<source_root>/xpolicylab/HexaShell`. Prepare an isolated RoboDojo installation;
do not replace another experiment's policy link. Apply the pinned source's
`scripts/patches/robodojo-layout-ids.patch` to this isolated RoboDojo checkout so
each requested layout is selected exactly. Install policy requirements from
the pinned source, prepare RoboDojo with its supported Isaac Sim environment and
assets, place `ffmpeg` on PATH for native video recording, and start the official
`services/sam3_server.py` separately.

Each new output directory contains `baseline.json`, policy and simulator logs,
and the unchanged official episode under `official/`. The receipt records the
edition, immutable source commit, actual limits and native result hash. A native
policy failure remains a scored failure. Gateway failures and missing simulator
verdicts remain separate, unscored attempts. Scripted checks (`--script`) explicitly
record that no model evaluation occurred.

The receipt's `native_run_id` also isolates RoboDojo's native videos and recovery
manifest. It is derived from the complete result directory, so concurrent layouts
can each use an `attempt-001` directory without sharing native recordings.

Defaults are `gpt-6-astra/high`, 100 turns, 5,400 seconds, a 90/60 image window,
motion v2, skills off and ladder off. Simulator task limits remain native. These
settings differ from historical Preview and LIBERO-PRO runs. Report them with the
edition rather than combining results under one method label.

The [shared adaptation](../hexa_shell/README.md) remains available as `hexa_shell`.
It is a port into RoboUse-RSI components at an earlier source revision and is not
an exact substitute for this official runtime. [All editions](../../../docs/experiments/hexashell-editions.md)

For the official LIBERO-PRO adapter, use `libero-baseline --method hexashell` with
an explicit `--skills` selection. It has separate simulator environments and
budgets; [reproduction commands](../../../docs/experiments/libero-reference-baselines.md)
describe the frozen source version and the 250-episode plan.
