# Run the official LIBERO-10-Swap baselines

`libero-baseline` invokes the original PyRUA-Lean or HexaShell standard runtime
through its official LIBERO-PRO adapter. It preserves native simulator verdicts
and keeps model evaluation separate from no-model simulator checks. This entry
was ported from the tested OpenRSI `3560c2b` launcher; the
[source specification](../../robouse_rsi/config/integrations/libero_baselines.json)
and upstream policies remain fixed. [Source provenance](../provenance/libero-baselines.json)

Prepare separate policy and simulator environments with the pinned sources'
requirements, LIBERO-PRO scene assets and the full SAM3 weights. PyRUA-Lean also
requires its official full Pi0.5 checkpoint unless a compatible shared policy
endpoint is explicitly configured. The [environment guide](../../environment/README.md)
describes simulator installation. Supply paths to these environments rather than
installing policy dependencies into the controller environment.

```bash
python -m robouse_rsi libero-baseline prepare --root data/libero-official
python -m robouse_rsi libero-baseline verify --root data/libero-official
```

Preparation downloads clean, detached source checkouts and preserves their own
license files. It does not install environments, download weights or run a model.
It requires a new destination and never resets an existing checkout.

Use a plain file containing `export NAME=literal` assignments for simulator
dependencies and asset paths. `--sim-env` does not execute shell code. Credentials
come from the environment variable named by `--api-key-env`; the key is never put
in a command or receipt. Set `OPENAI_API_KEY` and, when needed, `BASELINE_API_BASE`
in your shell through your usual credential setup.

```bash
# HexaShell standard + frozen official Skills, one held-out initial state.
python -m robouse_rsi libero-baseline run --root data/libero-official \
  --method hexashell --python /absolute/policy/bin/python \
  --sim-python /absolute/libero-pro/bin/python --sim-env /absolute/simulator.env \
  --task 0 --seed 20 --gpu 0 --skills --sam3-url http://127.0.0.1:18300 \
  --model gpt-6-astra --reasoning high --api-base "$BASELINE_API_BASE" \
  --output runs/hexashell-skills-task0-state20
```

Start the pinned HexaShell `services/sam3_server.py` separately before model
evaluation. Omit `--skills` to select the standard runtime without task guidance.
The fixed LIBERO adapter and skill pages are at `0a2099b`; they have no changes
through the RoboDojo standard pin `761ad63`. Model settings are explicit.

For PyRUA-Lean, select `--method pyrualean` and its policy interpreter; omit the
HexaShell-only `--skills` flag. `--vla-endpoint HOST:PORT` and `--sam3-endpoint
HOST:PORT` can select verified shared Pi0.5 and SAM3 services. Otherwise the
official runtime owns its local backends. Both methods default to 40 replies and
7,200 seconds; their native action budgets differ: PyRUA-Lean 10,000 steps,
HexaShell 520 control steps plus 10 settling steps.

Replace `run` with `smoke` to verify two RGB cameras and a real simulator action
without calling a model. These checks write `smoke.json` with
`kind=simulator_smoke_not_policy_evaluation` and must not enter success-rate totals.
`--dry-run` previews either command without launching it.

```bash
# Ten tasks x states20–44 =250 model episodes, avoiding Skills development states.
python -m robouse_rsi libero-baseline batch --root data/libero-official \
  --method hexashell --python /absolute/policy/bin/python \
  --sim-python /absolute/libero-pro/bin/python --sim-env /absolute/simulator.env \
  --seed 20 --seed-count 25 --gpu 0 --skills --sam3-url http://127.0.0.1:18300 \
  --model gpt-6-astra --reasoning high --api-base "$BASELINE_API_BASE" \
  --output runs/libero-skills-250
```

For parallel evaluation, start independent workers with the same `--shard-count`
and distinct `--shard-index`, GPU and output directory. Their task/state plans are
disjoint. Resuming the same output verifies its saved plan and native outcomes;
valid policy failures are retained without retry. Up to `--attempts` infrastructure
attempts are allowed per case. Change the output directory when changing settings.

Each scored attempt retains `baseline.json`, `launch.log` and the unmodified
official episode under `episode/`. Read `native_result.success` from a completed
receipt, rather than a model's finish claim. The Skills evaluation uses states
20–44; the official comparison subset20–29 and the earlier no-Skills states0–24
are [reported separately](../evaluation/libero-pro.md).
