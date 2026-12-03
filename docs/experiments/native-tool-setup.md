# Native tool sessions and reference models

The planner uses a persistent Codex session to inspect experience, locate objects with SAM3, delegate action chunks to Pi0.5, and execute motion primitives. RoboDojo returns the observations and task score.

## Dependencies and downloads

Start with the [controller installation](../quickstart.md#install-and-preview). The episode requires Linux, an Isaac Sim 5.1-compatible RTX GPU, and enough GPU memory for the simulator, Pi0.5, and SAM3. Run the following from the repository root with the controller active. The source preparation step fetches the pinned simulator bridge, RLinf, OpenPI, and SAM3 packages used below.

```bash
codex login status
bash environment/install.sh --env robodojo
python3 environment/prepare_sources.py robodojo-tools
test -x .venvs/planner/bin/python || uv venv --python 3.11 .venvs/planner
test -x .venvs/reference-policy/bin/python || uv venv --python 3.11 .venvs/reference-policy
uv pip install --python .venvs/planner/bin/python -r environment/controller/native-planner-requirements.in
uv pip install --python .venvs/reference-policy/bin/python --no-deps -r environment/policies/reference-policy-resolved.txt
uv pip install --python .venvs/robodojo/bin/python --no-deps -e third_party/robodojo-runtime
export ROBOUSE_RSI_DATA_ROOT="$PWD/data/robodojo"
python -m robouse_rsi assets robodojo --task general_pickup --seed 0 --layout 0
```

Pi0.5 uses the official RoboDojo checkpoint `59999`, and SAM3 uses `facebook/sam3`. The download list includes the tokenizer, and the repository revision, file length, and available SHA256 are fixed. By default, environment proxies are ignored, and support for resume transmission is enabled.

```bash
python -m robouse_rsi assets download \
  --manifest assets/manifests/robodojo_pi05_sam3.json \
  --destination . --receipt runs/reference-assets.json
```

Pi0.5 uses `hf-mirror.com` for large files, while SAM3 uses ModelScope. The total original model weights amount to approximately 16GB, and the converted Pi0.5 version occupies about 7GB. The downloaded receipt file saves the actual SHA256 hash; changes to the global proxy will not affect other programs. Only explicitly using `--allow-proxy` will read the environment proxy.

```bash
JAX_PLATFORMS=cpu CUDA_VISIBLE_DEVICES='' \
  .venvs/reference-policy/bin/python -m rlinf.utils.ckpt_convertor.convert_openpi_jax_to_python \
  --checkpoint-dir data/checkpoints/pi05_robodojo_59999_jax \
  --config-name pi05_aloha \
  --output-path data/checkpoints/pi05_robodojo_59999_torch
mkdir -p data/checkpoints/pi05_robodojo_59999_torch/RoboDojo/arx_x5
cp data/checkpoints/pi05_robodojo_59999_jax/assets/arx_x5_sim/norm_stats.json \
  data/checkpoints/pi05_robodojo_59999_torch/RoboDojo/arx_x5/norm_stats.json
```

Here `pi05_aloha` is the network structure configuration used by the converter; inference uses `pi05_robodojo_arx_x5`. The tokenizer in the configuration points to `data/tokenizers/paligemma/tokenizer.model`, which should use the official PaliGemma tokenizer (corresponding MD5 `1420adc9856720a559e8a87284b195e2`), and should not be replaced with a different vocabulary.

**Set the checkpoint layout explicitly.** The training state, actions, and normalization statistics for checkpoint `59999` use `[left arm (6), left gripper (1), right arm (6), right gripper (1)]`. The reference RLinf interface defaults to grouping both arms before both grippers. The example sets `checkpoint_layout: interleaved` to reorder inputs and outputs at the adapter and applies the delta-action mask `(6,-1,6,-1)`. This preserves the network and weights. Use `grouped` only to diagnose the reference behavior; its results are unsuitable for comparisons with this checkpoint.

## Run an episode

The [single-episode recipe](../../robouse_rsi/recipes/experiments/native_tool_robodojo.yaml) uses GPT-6 Astra at medium effort and allows up to 40 model turns. A `pi0_pick` call requests eight action chunks by default and accepts up to 40. The executor checks the stop condition after each action.

The command below runs the [exploration recipe](../../robouse_rsi/recipes/experiments/native_exploration_robodojo.yaml), which can make two attempts and publish experience. For one evaluation episode, pass `robouse_rsi/recipes/experiments/native_tool_robodojo.yaml` as the agent configuration instead. Choose a fresh results directory for each run. After reviewing and accepting the NVIDIA Omniverse license, run:

```bash
export OMNI_KIT_ACCEPT_EULA=YES
mkdir -p data/memory/robodojo-local
# Initialize the index only for a new, empty knowledge base.
test -f data/memory/robodojo-local/MEMORY.md || \
  printf '# Memory\n\nNo published experience yet.\n' > data/memory/robodojo-local/MEMORY.md
PYTHONPATH=. .venvs/robodojo/bin/python -m robouse_rsi serve robodojo \
  --task general_pickup --layout 0 --seed 0 --data-root "$ROBOUSE_RSI_DATA_ROOT" \
  --results-root runs/native-exploration \
  --runtime-backend steppable --placement-settle-steps 1000 \
  --rollout agent \
  --agent-config robouse_rsi/recipes/experiments/native_exploration_robodojo.yaml \
  --max-steps 700 --headless --enable_cameras
```

The number of actual steps controlled is constrained by both `max-steps` and the task's native upper limit. For example, the native upper limit for `general_pickup` is 200 steps. Each run should use a new result directory, preserving the trajectory and scores from each attempt.

To reuse existing experience, separate the `run` configuration into its own run configuration and set `experience.mode: evaluate`. The runner will compare experience library snapshots before and after the test. To replay a successful attempt, use the freeze and replay commands described below. [Exploration and Memory Configuration](../../robouse_rsi/methods/harness_vla/README.md)

## Service responsibilities

| Configuration Options | Responsibilities |
| --- | --- |
| `native_session` | Codex SDK in independent Python processes + local MCP, persistent tool dialogue; currently, the native backend is Codex |
| `local_policy / pi05_rlinf` | Isolate RLinf/OpenPI dependencies, receive observations, and return action chunks |
| `local_adapter / sam3` | Isolate and segment the model environment, exposing the `segment` via a universal RPC. |
| `attached_benchmark` + `steppable` | Run benchmark control, observations, reset, and scoring in the simulation main thread |
| `codex_structured` reflection | Extract experience from previously saved observations, actions, and feedback for subsequent episodes. |

This configuration uses Codex's native persistent conversation. Other roles can optionally use OpenAI-compatible or Qwen structured services, with the historical compression method depending on the backend. Native persistent conversations for Claude and the general API are not yet supported. Robot operations must be invoked through registered capabilities.


Reuse successful trajectory generation for read-only replay configuration:

```bash
python -m robouse_rsi memory freeze --run /path/to/successful-attempt \
  --task general_pickup --output runs/pickup-plan.json
```

Generate replay configuration that can be directly passed to the host.

```bash
python - <<'PYCONFIG'
import json
from pathlib import Path
import yaml
config = yaml.safe_load(Path("robouse_rsi/recipes/experiments/native_exploration_robodojo.yaml").read_text())["run"]
config["experience"]["mode"] = "evaluate"
config["experience"].pop("cell", None)
config["replay"] = {
    "task": "general_pickup",
    "plan": json.loads(Path("runs/pickup-plan.json").read_text()),
}
Path("runs/pickup-replay.yaml").write_text(yaml.safe_dump(config, sort_keys=False))
PYCONFIG
```

Use the same host command, replace `--agent-config` with `runs/pickup-replay.yaml`, and use the new `--results-root`. Reuse the same capability executor, and the `GroundedPlanAgent` does not invoke the planning model.
