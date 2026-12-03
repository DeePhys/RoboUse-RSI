# Run LIBERO-PRO

Run the commands from the repository root after the [controller installation](../quickstart.md#install-and-preview). The full episode needs Linux, NVIDIA EGL rendering, GPU memory for Pi0.5 and SAM3, uv, and a Codex login with access to the configured model.

## Install dependencies and assets

The simulator uses Python 3.11, MuJoCo 3.3.0, and robosuite 1.5.2. The policy and planner run in their own Python environments. The policy requirements include editable packages from pinned checkouts. Prepare those checkouts before installing the requirements.

```bash
bash environment/install.sh --env libero-pro
```

### Check the simulator

Before downloading weights or starting the planner, reset a real scene and execute one zero action. This checks the suite assets, MuJoCo, and camera rendering in the simulator environment.

```bash
MUJOCO_GL=egl PYOPENGL_PLATFORM=egl .venvs/libero-pro/bin/python -c '
from tempfile import TemporaryDirectory
from robouse_rsi.integrations.benchmarks.libero import LiberoEnvironment
with TemporaryDirectory() as directory:
    env = LiberoEnvironment(suite="libero_10_swap", task=0, seed=1, config_root=directory)
    try:
        env.reset()
        env.step([0.0] * 7)
        print(env.identity, env.steps, env.observation["main_images"].shape)
    finally:
        env.close()
'
```

The final line should show `reset_id` 1, step count 1, and an RGB image shape of `(256, 256, 3)`.

### Install the model services

```bash
python3 environment/prepare_sources.py libero-policy
test -x .venvs/libero-policy/bin/python || uv venv --python 3.11 .venvs/libero-policy
test -x .venvs/planner/bin/python || uv venv --python 3.11 .venvs/planner
uv pip install --python .venvs/libero-policy/bin/python --no-deps -r environment/policies/libero-policy-resolved.txt
uv pip install --python .venvs/planner/bin/python -r environment/controller/native-planner-requirements.in
python -m robouse_rsi assets download --manifest assets/manifests/libero_pi05.json --destination . --receipt runs/libero-policy-assets.json
python -m robouse_rsi assets download --manifest assets/manifests/libero_perception_tokenizer.json --destination . --receipt runs/libero-perception-assets.json
codex login status
```

By default, the downloader ignores proxy settings in environment variables and reuses existing files that pass verification. Assets for LIBERO-PRO come from the corresponding source code version. When selecting the Codex native conversation model configuration, a login must be completed under the running user; see [Native Tool Conversation](native-tool-setup.md) for service interfaces.

## Configure and run an episode

The [example recipe](../../robouse_rsi/recipes/experiments/native_tool_libero.yaml) runs `libero_object_swap`, task 2, seed 0. To try `libero_10_swap`, copy the recipe, edit `services.environment.settings.settings` in the copy, and select a task index from 0 to 9 and a seed. The environment's `max_steps` is 10,000 in this recipe. The planner uses `native_session` with the Codex backend.

```bash
mkdir -p runs
recipe=runs/libero-example.yaml
cp robouse_rsi/recipes/experiments/native_tool_libero.yaml "$recipe"
# Edit "$recipe" here if you want a different task or suite.
python -m robouse_rsi agent --config "$recipe" --output runs/libero-pro-example --dry-run
MUJOCO_GL=egl PYOPENGL_PLATFORM=egl .venvs/libero-pro/bin/python -m robouse_rsi agent --config "$recipe" --output runs/libero-pro-example
```

The preview reports `execution: not_started`. The second command starts the simulator, planner, Pi0.5 and SAM3. Use a fresh output directory for each real run.

The default experience directory is `data/memory/libero-local`. To evaluate the published reference memory, download it and set `experience.root` in your copy to `data/memory/libero-reference-astra`.

```bash
python -m robouse_rsi assets download --manifest assets/manifests/libero_reference_memory.json --destination . --receipt runs/libero-memory-assets.json
```

When comparing configurations with and without experience, record the source of the experience library and the snapshot hash. When evaluating a new scenario, choose tasks or seeds absent from the experience library, and ensure the same snapshot is used before and after the test.

## Control and scoring

The LIBERO-PRO adapter provides image data, status information, calibration inverse projection, and OSC primitives. Model images and calibration images have their own direction conventions and cannot be directly treated as pixels in another view. Input transformations are handled by the adapter.

Read `task.success` and `execution.status` in `runs/libero-pro-example/episodes/<episode_id>/result.json`. The agent calls `finish` to request termination. Action execution stops as soon as the environment terminates. View the results in the viewer using the time-stamped logs, camera images, and final scores. [Trajectory Viewer](../../robouse_rsi/ui/README.md)

| Component | Entry point |
| --- | --- |
| Lifecycle and Task Selection | [libero.py](../../robouse_rsi/integrations/benchmarks/libero.py) |
| Public Environment Protocol | [Benchmark Guide](../../robouse_rsi/integrations/benchmarks/README.md) |
| Model and Primitive Services | [Service Guide](../../robouse_rsi/runtime/services/README.md) |
| Experience Selection and Freezing | [Memory](../../robouse_rsi/context/README.md) |

`libero_pro` is registered separately from the standard `libero`. Their dependencies, task sets, and policy weights cannot be interchanged simply by renaming; for the standard LIBERO method, see [EMERGE-Policy](../../robouse_rsi/methods/emerge_policy/README.md) and [EmbodiedEVO](../../robouse_rsi/methods/embodied_evo/README.md).
