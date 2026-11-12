# EmbodiedEvo program and knowledge boundaries

The `embodied_evo` method uses the existing Agent runner and isolated persistent
cell kernel. `get_instruction`, `get_observation`, `step` and `reset` are the public
program API. Each executed control is recorded at the benchmark boundary with
its before/after RGB and state, including controls executed before a Python error.
Submitted programs are retained as `programs/code-NNNN.py` and `.json` feedback;
`programs/workspace/solution.py` is the latest editable version.

On the attached RoboDojo host, a rigid Playground captures the initialized scene.
`reset()` restores that physical snapshot and per-scene native control allowance,
retaining Python definitions and variables. Submission counts, total controls and
elapsed wall time continue accumulating. The code budget includes model waiting
time. `max_executions`, per-scene `max_steps`, `wall_timeout` and per-cell `timeout`
are separate limits. Cloth/fluid snapshots are rejected. Other environments do
not receive a same-scene reset callback until they implement this guarantee.

Configure `knowledge_root` and `frozen_root` separately. Playground writes only
relative `skills/` and `lessons/` files through the knowledge tools. A rewrite
keeps the prior content and new digest in `.versions/`; the tool result identifies
that revision. `knowledge.freeze` creates a new snapshot and refuses to overwrite
an existing freeze. The content digest covers executable Skill sources and text
Lessons. No learned task experience is shipped in OpenRSI.

A Test uses `phase: test`, the chosen `frozen_root` and a fresh working knowledge
directory. It creates a new Agent, Python namespace, workspace and simulator.
`knowledge.read` returns the frozen files; Test cannot write/freeze knowledge or
reset the scene. To invoke a Skill, include its exact source in the new control
program and initialize its documented dependencies in the new namespace. Do not
copy arbitrary Playground variables or another Test's programs into a Test.
Record the frozen file/content checksums before and after a test group.
The validated frozen files and digest also remain in each Test decision's explicit
context, so a recent-history selector cannot silently discard the fixed experience.

Use `openrsi/config/embodied_evo.robodojo.example.json` with the attached host:

```bash
python -m openrsi agent --config openrsi/config/embodied_evo.robodojo.example.json --dry-run
python -m openrsi serve robodojo --task TASK --seed SEED --layout LAYOUT \
  --data-root /absolute/robodojo-data --results-root ../runs --port 19247 \
  --rollout agent --agent-config openrsi/config/embodied_evo.robodojo.example.json \
  --max-steps 80 --headless --enable_cameras --device cuda:0
```

Use the prepared simulator interpreter and separate `OPENRSI_DATASET_PYTHON`.
Configure/start the model relay worker separately, or replace its service binding.
For the team's UI workflow, put this exact command and finite total timeout into
the [launch manifest](ui-experiment-launch.md). Choose fresh knowledge/frozen paths
before each new Playground. RoboDojo input to the code Agent is RGB and public
robot proprioception; depth, object ground truth and calibration are excluded.

For the same-Playground distilled-vs-full-history control, export the ordered
programs and public feedback, including cell-boundary camera observations:

```python
from openrsi.evaluation.records.embodied_evo_history import export_public_history
receipt = export_public_history('/absolute/finished/playground/run',
                                '/absolute/frozen/history.json')
```

The exporter excludes private simulator metadata and model/system messages.
For the history condition only, set Test `code_session.context_file` to that file
and `context_sha256` to the receipt checksum, and use an empty Skills/Lessons
snapshot. The Agent receives this explicitly loaded history as evidence. The
distilled condition instead reads the original Playground's frozen Skills/Lessons.
Hold target task, model, scenes and Test budgets constant; report actual input
and total tokens plus benchmark outcomes. A successful loader test establishes
interoperability, not transfer benefit. Same/related/mismatched/no-knowledge
conditions similarly require recorded experience sources and matched Test scenes.

Local manipulation success must be supported by observation evidence separately
from whole-task success. Executed but unverified controller code and hypotheses
may be saved with that limitation; they must not be labelled a learned grasp.

Host primitive failures use the existing cell kernel's `RobotError` wrapper.
For example, a Test `reset()` denial is a `RobotError` whose message includes
`PermissionError: reset forbidden in this session`; catch `RobotError` inside a
cell when checking that boundary. The local workspace `open()` guard raises
`PermissionError` directly. Store multiline Python source with triple quotes or
copy its definitions directly; a newline inside an ordinary quoted string is a
syntax error and still consumes one code submission.
