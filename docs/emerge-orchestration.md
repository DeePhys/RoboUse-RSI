# EMERGE episode coordination

`emerge.orchestration` enables the native coordination path. The existing
`emerge` configuration without this option retains the v0.3 verification preset.
No task recipes, learned facts or cross-episode memory are supplied.

```bash
python -m openrsi agent --config openrsi/config/emerge.orchestration.example.json --dry-run
python -m openrsi agent --config openrsi/config/emerge.orchestration.example.json
```

Choose the model adapter, benchmark and budgets before running. The example uses
the existing LIBERO action interface. RoboDojo uses its attached host, complete
dual-arm command dictionaries and the existing policy bindings instead.

| Mechanism | Implementation | Evidence |
|---|---|---|
| Explicit plan / current step | `orchestration/planning/emerge.py` | Episode `method-state/emerge/PLAN.md` and `view.json` |
| Local recovery / revised unfinished plan | `orchestration/workflows/emerge.py` | Recovery push/pop events and preserved completed steps |
| Independent blocking checks | `evaluation/verification/emerge.py` | Separate pre/during/post delegate inputs; no main history or repair tools |
| Progressive operational tools | `orchestration/agents/emerge.py`, `orchestration/assembly/emerge.py` | Capability summary → `emerge.tool` full schema → execution permission |
| Fresh facts / context consolidation | Same components | `MEMORY.md`, `HISTORY.md`, archived event evidence and current model input |
| Actual perception delegate | `orchestration/agents/perception.py`, `orchestration/assembly/perception.py` | SAM3 measurements, independent concise report, query IDs and optional geometry |

The main Agent writes objects, changes, preconditions and criteria through
`emerge.plan`. `plan.revise` preserves completed steps and replaces unfinished
steps. Execution tools are omitted from the decision schema until an active
plan, selected tool documentation and execution mode exist. Runtime checks the
same permission again before execution. Passed post-action evidence for the
same active goal is required to advance. A passed recovery pops only that branch;
the suspended parent still needs its own verified execution.

Checks run before the tool, after each configured number of actual controls,
and after the tool. A failed/unknown check blocks continuation and pushes a local
recovery; the main Agent chooses the corrective action. Monitor failure stops
the remaining action chunk while retaining the controls already executed.
`monitor_tolerance_rad` describes command tracking, separately from the plan's
goal tolerance. Specialist calls are waiting calls; there is no parallelism claim.

Optional perception uses the existing `perception` binding plus
`emerge.orchestration.perception_role`. Permit `emerge.perceive` in the main
Agent's tools. Each query invokes real `segment`, then a fresh independent
specialist summarizes objects/relationships/task regions from measured results.
`geometry_tool`, when supplied, must name a configured read-only service tool
accepting `row`, `col`, `camera`. On RoboDojo, `back_project` supplies calibrated
public RGB-D geometry: this is an explicit replacement for VGGT, not VGGT output.
Neither geometry nor depth is added to EmbodiedEvo's observation interface.

`sam3_transformers` is an optional text-only SAM3 adapter for a local Transformers
checkpoint directory. It shares the existing segmentation validation and
top-mask selection. The native `sam3` adapter remains available for interactive
point prompts. Both load lazily and can run in the existing `local_adapter`
isolated process. Install the project's base dependencies plus a compatible
Torch/Transformers stack in that separate environment; use a matching TorchAudio
build when the inherited environment contains TorchAudio. Checkpoint access and
terms are managed separately from source installation.

This path does not implement Cosmos future-frame generation or candidate value
scoring. Generic imagination interfaces do not establish that conditional
acceptance item. Upstream coordination design is pinned to EMERGE-Policy
`d6d0a2e2016ce363be8a9c5352c849a161291aef`; original notices remain in `licenses/`.

Validation combines contract tests with separately recorded native runs. Tests
use controlled substitutes for goal failures, monitor deviations and stale facts;
native receipts must be consulted for actual model/simulation coverage and task
success. The built-in UI reads `view.json`, displaying the same plan and stack.
