# Native policy window supervision

The native Python path composes existing OpenRSI interfaces. It imports no
Spotter or RoboICL method package. The FlashVLA dependency supplies only the
Pi0.5 neural network and checkpoint processors; RoboDojo supplies the simulator.

- `robot/models/pi05_flash.py`: strict local checkpoint loading, official legacy
  key conversion in memory, quantile normalization, tokenizer and joint mapping.
- `services/codex_structured.py`: image + JSON Schema inference. `screen` and
  `judge` share a service with separate effort profiles; no robot/tool execution.
- `detection/window_review.py`, `context/window_review.py`: evidence and decision
  contracts. Risk threshold 7, two consecutive flagged windows before judgment.
- `runtime/supervised_rollout.py`: policy windows, at most one window of screen
  look-ahead, fresh expert observation, bounded repair, handback and mandatory
  verification. API errors terminate and preserve diagnostics.
- `runtime/recovery/robodojo_supervision.py`: native cameras, measured joints,
  world-frame IK primitives, terminal scoring. Only the main thread acts.
- `tools.ModelAPI.execute_plan`: public repair capability through service routing.
- `memory.InteractionMemory`: ordinary policy/repair interactions in canonical
  units. Context is selected from memory, not by loading past output files.

The expert receives RGB and proprioception, without success predicates or object
poses. Repairs support `nudge`, `rotate`, and `gripper`, four primitives and forty
control steps per intervention, two interventions maximum. Repairs charge the
same overall action budget as policy actions. There is no rewind. The next
policy window is judged directly, bypassing screening, and cannot immediately
trigger another repair.

## Local run

Prepare the model overlay with `bash environment/install-pi05.sh`, the local
checkpoint and PaliGemma tokenizer. All checkpoint inference is offline; the
Codex reviewer requires its existing signed-in account and network access.

From the project root, start the policy process:

```bash
HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 .venvs/pi05/bin/python -m openrsi.cli.main serve policy \
  --config openrsi/config/models/pi05_flash_robodojo.example.json
```

Start one environment in a second terminal after accepting the NVIDIA license:

```bash
PATH="$PWD/.venv/bin:$PATH" OMNI_KIT_ACCEPT_EULA=YES .venv/bin/python -m openrsi.cli.main serve robodojo \
  --task align_blocks --seed 0 --layout 0 --data-root data/robodojo \
  --results-root runs/my-supervised-trial --port 19120 --rollout supervised \
  --max-steps 400 --window-chunks 1 --review-model gpt-6-astra \
  --enable_cameras --headless
```

The simulator launches `ffmpeg` for recording. When invoking the virtual-environment Python
by absolute path without activation, include its `bin` directory in `PATH` as above.

The example uses 10 actions per policy call and 1 call per screen window.
`--max-steps` is an explicit test cap, not a claim of the full paper evaluation.
Use a fresh results directory for every trajectory. `supervision/` contains
role bindings, all model inputs/outputs/usage, labeled snapshots, events,
canonical memory units and termination status. Native benchmark videos and
`_result.json` provide independent task scoring.

This validates the supervision mechanism with RoboDojo, Pi0.5 and Codex. It does
not reproduce paper numbers or verify Qwen screening quality. Multi-round repair,
full pixel-unprojection planning and online example learning are not enabled in
this native path. Existing RoboCasa/RoboTwin shell supervision remains separate.

Export saved videos/keyframes with `python -m openrsi.cli.main analysis supervision <batch>`.
Add `--audit` for a separate xhigh Codex diagnosis of saved evidence; this is explicitly
post-hoc and never changes online decisions, actions or benchmark scores.

The first real local test used four calls per window (40 actions). It terminated
at step 44 before a confirmed intervention, so subsequent defaults use one call
(10 actions) and explicitly check task/object/action consistency. Those revised
defaults have unit coverage but have not been rerun as a second trajectory.
