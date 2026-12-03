# Paired experiment: does frozen experience help on a new layout?

In the `libero_10_swap` task 0 of LIBERO-PRO, explore using seed 0, saving the observed experience to Skills/Lessons. Then compare two independent runs on the same test layout: one reading an empty snapshot, and the other reading the snapshot generated during exploration. Both runs use the same EmbodiedEVO control method, model, test instructions, and tool budget. This short experiment is used to check knowledge transfer and its cost; estimating success requires more paired test scenarios.

[Document Index](../README.md) · [Executable Configuration Examples](paired_knowledge.py) · [Campaign Phase and Recording](research-workflows.md)

## Set up the environment

Run from the root of the source code repository. Simulation requires Linux, a MuJoCo/EGL rendering environment, and LIBERO-PRO scene assets. The model uses the `codex_structured` configuration from [EmbodiedEVO run configuration](../../robouse_rsi/methods/embodied_evo/runtime.yaml), with the default model being GPT-6 Astra. Formal execution requires the Codex CLI already logged in and capable of using the selected model. The model generates control code directly; this example does not require a VLA checkpoint.

```bash
bash environment/install.sh --env libero-pro
```

To check the scene and camera before making model calls, run the [simulator check](libero-pro.md#check-the-simulator).

## Generate and preview the configuration

Choose a directory that does not already exist. In the same terminal, generate the configuration and preview its four stages. If you have already generated the configuration, skip the generator command.

```bash
sim_python=.venvs/libero-pro/bin/python
pair=runs/paired-knowledge-seed1
"$sim_python" docs/experiments/paired_knowledge.py "$pair" --test-seed 1
"$sim_python" -m robouse_rsi campaign --config "$pair/campaign.json" --output "$pair/run" --dry-run
```

The generator produces a complete campaign and a blank control snapshot from [Library Method Configuration](../../robouse_rsi/methods/embodied_evo/settings.yaml), with `$pair` as the new directory. The preview should sequentially display the following four stages:

| Phase | Scenario | readable experience | output |
| --- | --- | --- | --- |
| `control` | task 0, seed 1 | Empty snapshot, read-only during test | Native decision for inexperienced group |
| `explore` | task 0, seed 0 | The writable workspace for this experiment | The agent writes to the `skills/` or `lessons/` directory based on execution feedback. |
| `freeze` | No simulation | Read exploration results | Fixed files and content hashes; if no product is generated, the campaign stops here |
| `with-knowledge` | task 0, seed 1 | Frozen exploration snapshot, read-only during test | Experienced group native decision |

The task has 50 initial states in the fixed source code, with index 0 reserved for exploration. Available test seeds are 1–49. By default, both test seeds 1 should result in `reset_id=1`.

## Run the paired experiment

Each test creates a new model session, Python workspace, and simulation environment. The example sets the environment limit to 40 control steps and the agent budget to 30 policy steps, 12 decisions, and 12 tool calls. An episode can therefore end before the environment limit. Execution will start the simulation and invoke the model.

```bash
MUJOCO_GL=egl PYOPENGL_PLATFORM=egl "$sim_python" -m robouse_rsi campaign \
  --config "$pair/campaign.json" --output "$pair/run"
```

## Compare outcomes and costs

View the `trials` in `run/campaign.json`, extract the `success` values from `control` and `with-knowledge` trials. The top-level `evaluation` only aggregates explicit bindings of frozen knowledge; when computing paired results, read two rows of trial data. If simulation or service interruption occurs, retain the `status` and empty judgment; count only test pairs where both sides have been scored.

```bash
"$sim_python" - "$pair/run/campaign.json" <<'PY'
import json
import sys

with open(sys.argv[1]) as f:
    report = json.load(f)
for trial in report["trials"]:
    if trial["stage"] in ("control", "with-knowledge"):
        print(trial["stage"], trial["status"], trial["success"], trial["directory"])
PY
```

- **View two sets of received experiences.** Expand `frozen_knowledge` in the first model request of each set. Confirm the snapshot versions using `files` and `sha256` from `empty-snapshot/knowledge.json` and `run/knowledge/shared/frozen/knowledge.json`. Both sets of tests start from a new session, passing only the files from the snapshot.
- **Comparison of Results.** First, verify that the suite, task, seed, initial scene identifier, and budget are identical across both groups, then compare the outcomes reported by the environment. When using a different initial state that was not part of the exploration, use a new output directory. To evaluate the performance of the same experience across multiple scenarios, fix a snapshot and hash of the exploration, and assign a blank snapshot for each test scenario. Re-running the entire example will generate new experience.
- **Cost Comparison.** In the directory of each trial, inspect the time per episode, number of LLM/VLM requests, input tokens, cached input tokens, and output tokens. Report the costs for both test groups, and separately list the cost of the `explore` step. Mark usage as missing when the model does not report it. Deduplicate cumulative session usage according to the recording rules. [Run Record Format](../../robouse_rsi/runtime/RECORDING.md)

To study cross-task transfer, specify an exploration task and a test task separately. This example compares different initial states of the same task.
