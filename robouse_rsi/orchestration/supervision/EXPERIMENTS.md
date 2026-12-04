# Spotter supervision experiments

This document introduces the configuration, demonstration requirements, and results comparison for six supervised conditions. The source version is available at [Spotter Source Explanation](../../../THIRD_PARTY_NOTICES.md#spotter). Prepare the model, environment, and services according to the supervised guidelines corresponding to the benchmark before running; the execution does not depend on the original Spotter repository.

## RoboCasa / RoboTwin

`supervise` provides six explicit presets:

| Table conditions | `--preset` | difference |
| --- | --- | --- |
| Qwen short context | `qwen-short` | TEL=3, KEEP=3, COMPACT=22000, maximum 3 interventions, one risk confirmation; π0.5 window 2 blocks |
| Qwen full context | `qwen-full` | Full context settings for each strategy in the original version |
| Qwen 1-shot | `qwen-one-shot` | full context + 1 approved demonstration |
| GPT with screener | `gpt-screen` | Local Qwen screening, GPT responses evaluation |
| GPT no screener | `gpt-no-screen` | Each determinable window directly requests GPT |
| GPT 1-shot | `gpt-one-shot` | GPT + Qwen screening + 1 approved demonstration |

For example, check local resources first, then run the service after it is ready:

```bash
python -m robouse_rsi supervise pi05 OpenSingleDoor:500:0 --preset qwen-short --preflight
python -m robouse_rsi supervise pi05 OpenSingleDoor:500:0 --preset qwen-short --arm treat
```

`pi05` and `cosmos` correspond to RoboCasa, `robotwin` corresponds to RoboTwin. The original six-row table originates from RoboCasa; the migration to RoboTwin uses its own default values, which do not represent a replication of the RoboCasa table.

All preset fixed sync supervision, disable rewind, step multiplier 1.8, disable learning; Qwen's thinking setting set to 0. Full context KEEP/COMPACT set to RoboCasa 20/110000, RoboTwin 10/40000; TEL set to Cosmos 40, π0.5 10, RoboTwin 10. Short context: simultaneously change context, confirmation, and intervention budget; cannot simply change history length to be considered the original condition.

Explicit CLI arguments and algorithm environment variables for rejecting preset conflicts, and check whether `environment/env.sh` overrides these values. Machine paths, service addresses, credentials, and demonstration library paths are still managed by existing service configurations. Custom experiments may omit `--preset`, preserving the original entry behavior. When no `--experiment-name` is specified, each preset uses a different name; repeated runs should still specify a new `--experiment-name`.

GPT is configured to use the `api` channel, with credentials provided by existing providers such as `OPENAI_RESPONSES_URL` and `OPENAI_API_TOKEN_FILE`. While local Codex can be used to run custom experiments with `--engine codex --model gpt-6-astra --execution sync`, its calling protocol differs from the predefined API.

## Native RoboDojo configuration

Native entry continues to use `serve robodojo --rollout supervised --reviewer-config FILE`. Six configuration files are located in `robouse_rsi/recipes/supervision/`:

| Conditions | reviewer configuration |
| --- | --- |
| Qwen short | [spotter_robodojo_qwen_short.yaml](../../recipes/supervision/spotter_robodojo_qwen_short.yaml) |
| Qwen full | [spotter_robodojo_qwen_full.yaml](../../recipes/supervision/spotter_robodojo_qwen_full.yaml) |
| Qwen 1-shot | [spotter_robodojo_qwen_one_shot.yaml](../../recipes/supervision/spotter_robodojo_qwen_one_shot.yaml) |
| GPT with screener | [spotter_robodojo_gpt_screen.yaml](../../recipes/supervision/spotter_robodojo_gpt_screen.yaml) |
| GPT no screener | [spotter_robodojo_gpt_no_screen.yaml](../../recipes/supervision/spotter_robodojo_gpt_no_screen.yaml) |
| GPT 1-shot | [spotter_robodojo_gpt_one_shot.yaml](../../recipes/supervision/spotter_robodojo_gpt_one_shot.yaml) |

To start Pi0.5 and the full simulation, see [NATIVE.md](NATIVE.md), replacing `--reviewer-config` with the selected file and using the new result directory. The model endpoint, model ID, and policy checkpoint must still match the actual deployment.

GPT examples use `structured_responses`; if using the local Codex login, change the `gpt` service to:

```yaml
gpt:
  adapter: codex_structured
  settings:
    model: gpt-6-astra
```

Remove `max_output_tokens` from the judge profile, retaining `effort`. The `with-screener` screen remains bound to the local Qwen; to use Astra for screening, the binding can be changed separately, but that represents different experimental conditions.

Native configuration behavior:

- `supervision.bounded: false` — uses synchronous supervision. `window_chunks`, `confirm_windows`, `max_interventions` control window, confirmation, and intervention budgets; the configuration value for window_chunks takes precedence over the CLI default.
- `supervision.history.telemetry_chunks` selects recent interactions, 0 for all; `keep_recent_turns` selects the number of recent completed judge turns to retain images, 0 disables judge history. When enabled, the first turn's images are preserved, while older turns are only kept as truncated text; actual stored memories are not discarded.
- Judge decisions by writing annotations into the existing `InteractionMemory` without increasing the number of execution steps. During runtime, evidence is selected from the memory, and context is rendered only, while the provider only transmits data.
- Set `screening: false, judge_without_screen: true` to send every window directly to the judge. Repairs still undergo validation. Setting only `screening: false` disables supervision.
- `supervision.one_shot: true` includes one demonstration. The runner resolves `fewshot_bank` relative to the reviewer configuration and uses the launch command’s `--task`. The judge and post-repair verifier receive the demonstration; the screener does not.

**The six RoboDojo conditions** use RoboDojo action primitives, judge output format, and policy chunk length. Review history is reconstructed from the run records. The original RoboCasa Qwen session’s token-triggered `COMPACT_AT` setting does not apply. Each repair allows up to 4 primitives and 40 control steps. For the RoboCasa experimental protocol, use `supervise --preset` as described above.

## Prepare one-shot demonstrations

The demonstration library must be downloaded separately or prepared, and the repository does not include model weights or demonstration images. Demonstrations for different benchmarks are stored separately and independently validated.

Store demonstrations in `data/fewshot_bank/<family>/<task>/<example>/`. Set `approved: true` in `notes.json`, and use `[[IMAGE:...]]` in `exemplar.txt` with image paths relative to the bank root. RoboDojo uses separate `family=robodojo` demonstrations with its own coordinate and action conventions.

The 1-shot mode checks the number of demonstrations, approval flag, and image upon startup. If the image is missing or damaged, repair the demonstration library and retry. When the number of task examples is insufficient, the selector sequentially searches for similar tasks and the same strategy family. Therefore, for reproducible experiments, the library version must be fixed, and the actual selected demonstration must be read from the episode records.

Each request, image, and model output is saved to a unified experiment log; effective supervision parameters and demonstration sources are written to the `metrics.supervision` field of the `episode.result.json`. The viewer reads this log. The exporter uses its model calls and executed actions to produce conversations and trajectories.

## Compare multiple runs

Create a JSON list: `{"runs": ["run-a", "run-b"]}`, relative to the list.

```bash
python -m robouse_rsi analysis supervision-compare --manifest comparison.json
python -m robouse_rsi ui runs
```

The former generates a same-name HTML list to compare the final states, success determination, and number of calls per role; the latter examines each interaction round, images, and control data.

Compare fixed tasks, seeds, policy weights, and budget, and record the model invocation protocol for each. The configuration name represents experimental conditions, and the success rate in the paper must be verified by running the corresponding task set in practice.
