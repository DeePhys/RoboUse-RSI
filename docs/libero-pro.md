# Run LIBERO-PRO

This guide will integrate LIBERO-PRO with the RoboUse-RSI Agent, motion primitives, and Pi0.5 policy. It is applicable to Linux/NVIDIA environments; requires simulation assets, model weights, and the model service selected in the configuration. The following commands are executed from the project root directory.

## Install dependencies and assets

LIBERO-PRO uses an independent Python 3.11, MuJoCo 3.3.0, and robosuite 1.5.2 environment. Source code locations and fixed commits are available in [LIBERO source list](../environment/sources/libero-reference-sources.json) and [model source list](../environment/sources/model-sources.json). First install the simulator. If you also use the reference policies, prepare their dependencies according to the model source list.

```bash
bash environment/install.sh --env libero-pro
uv venv --python 3.11 .venvs/libero-policy
uv venv --python 3.11 .venvs/planner
uv pip install --python .venvs/libero-policy/bin/python --no-deps -r environment/policies/libero-policy-resolved.txt
uv pip install --python .venvs/planner/bin/python -r environment/controller/native-planner-requirements.in
python -m robouse_rsi assets download --manifest assets/manifests/libero_pi05.json --destination . --receipt runs/libero-policy-assets.json
python -m robouse_rsi assets download --manifest assets/manifests/libero_perception_tokenizer.json --destination . --receipt runs/libero-perception-assets.json
```

By default, the downloader ignores proxy settings in environment variables and reuses existing files that pass verification. Assets for LIBERO-PRO come from the corresponding source code version. When selecting the Codex native conversation model configuration, a login must be completed under the running user; see [Native Tool Conversation](native-tool-setup.md) for service interfaces.

## Configure and run an episode

Copy [experiment configuration](../robouse_rsi/recipes/experiments/native_tool_libero.yaml), modify the service interpreter, weight path, task, seed, and budget according to the machine. By default, it uses the local experience directory `data/memory/libero-local`; it does not automatically load public experience libraries.

```bash
python -m robouse_rsi agent --config robouse_rsi/recipes/experiments/native_tool_libero.yaml --output runs/libero-pro-example --dry-run
MUJOCO_GL=egl PYOPENGL_PLATFORM=egl .venvs/libero-pro/bin/python -m robouse_rsi agent --config robouse_rsi/recipes/experiments/native_tool_libero.yaml --output runs/libero-pro-example
```

Preview checks only the configuration. Actual execution is managed by the simulation environment, with Pi0.5 and SAM3 running in separate service processes. A new output directory is used for each experiment. When exploring and freezing at the method level, start from the settings in [HarnessVLA](../robouse_rsi/methods/harness_vla/README.md).

To use publicly available reference experiences, explicitly download and modify `experience.root`:

```bash
python -m robouse_rsi assets download --manifest assets/manifests/libero_reference_memory.json --destination . --receipt runs/libero-memory-assets.json
```

When comparing configurations with and without experience, record the source of the experience library and the snapshot hash. When evaluating a new scenario, choose tasks or seeds absent from the experience library, and ensure the same snapshot is used before and after the test.

## Control and scoring

The LIBERO-PRO adapter provides image data, status information, calibration inverse projection, and OSC primitives. Model images and calibration images have their own direction conventions and cannot be directly treated as pixels in another view. Input transformations are handled by the adapter.

Read the task results from `benchmark-result.json`. The agent calls `finish` to request termination. Action execution stops as soon as the environment terminates. View the results in the viewer using the time-stamped logs, camera images, and final scores. [Trajectory Viewer](../robouse_rsi/ui/README.md)

| Component | Entry point |
| --- | --- |
| Lifecycle and Task Selection | [libero.py](../robouse_rsi/integrations/benchmarks/libero.py) |
| Public Environment Protocol | [Benchmark Guide](../robouse_rsi/integrations/benchmarks/README.md) |
| Model and Primitive Services | [Service Guide](../robouse_rsi/runtime/services/README.md) |
| Experience Selection and Freezing | [Memory](../robouse_rsi/context/README.md) |

`libero_pro` is registered separately from the standard `libero`. Their dependencies, task sets, and policy weights cannot be interchanged simply by renaming; for the standard LIBERO method, see [EMERGE-Policy](../robouse_rsi/methods/emerge_policy/README.md) and [EmbodiedEVO](../robouse_rsi/methods/embodied_evo/README.md).
