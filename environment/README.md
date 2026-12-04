# Environment setup

Start with the [controller installation and CPU preview](../docs/quickstart.md#install-and-preview). Run the commands below from the repository root with the controller environment active. Install Git and uv before preparing a simulator or policy.

| Component | Installation | Interpreter and prerequisites |
| --- | --- | --- |
| Controller and CLI | `python -m pip install -e '.[runtime]'` in the activated virtual environment | `.venv`, Python 3.10+ |
| RoboDojo | `bash environment/install.sh --env robodojo` | `.venvs/robodojo`, Python 3.11, Isaac Sim 5.1 and a compatible RTX GPU. [Prepare a scene and run](../docs/quickstart.md#run-your-first-episode) |
| RoboTwin | `bash environment/install.sh --env robotwin` | `.venvs/robotwin`, Python 3.10 and CUDA 12.1 nvcc for cuRobo |
| RoboCasa v0.2 | `bash environment/install.sh --env robocasa` | `.venvs/robocasa`, Python 3.10 and v0.2 assets. The [RoboCasa365 evaluation](../docs/experiments/configurations.md#robocasa365) requires a separate installation. |
| LIBERO-PRO simulator | `bash environment/install.sh --env libero-pro` | `.venvs/libero-pro`, Python 3.11. For Pi0.5 and SAM3, also complete the [policy setup](../docs/experiments/libero-pro.md). |
| OpenWAM service | `bash environment/install.sh --policy openwam` | `.venvs/openwam`, a C compiler and an NVIDIA driver compatible with the CUDA 12.8 PyTorch wheel |
| Pi0.5 and OpenWAM model components | `bash environment/install-unified.sh` | Optional model environment in `.venv`, Python 3.12 |
| Standalone Pi0.5 service | `bash environment/install-pi05.sh` | `.venvs/pi05`. Requires the controller environment and FlashVLA checkout. |
| Shared policy inference | [RoboScope Kit setup](#roboscope-kit) | Install in each server and client interpreter, Python 3.11+ |

You can install a simulator and policy together, for example `bash environment/install.sh --env robocasa --policy openwam`. To reuse an existing OpenWAM installation, add `--openwam-python /path/to/bin/python` and use that interpreter in the policy service configuration. Set `openwam_root` to the OpenWAM checkout containing `configs/deploy.yaml`.

Add `--sources-only` to fetch only the [pinned sources](sources/). Matching checkouts under `third_party/` are reused. If the installer reports a revision mismatch, preserve any local changes and supply the pinned revision before retrying.

## Locate data and weights

- `ROBOUSE_RSI_ASSETS` selects the external asset bundle root. By default, the project looks for a sibling `RoboUse-RSI-assets` checkout, then uses its user data directory.
- `ROBOUSE_RSI_DATA_ROOT` selects the RoboDojo scene directory for asset preparation and the episode launcher. Set it before downloading a scene and keep the same value when running the episode.
- Policy checkpoints and tokenizers have separate paths in each service configuration. Follow the [RoboDojo](../docs/experiments/native-tool-setup.md) or [LIBERO-PRO](../docs/experiments/libero-pro.md) guide to download the files into the directories its recipe expects.

## RoboScope Kit

Install RoboScope Kit for shared policy inference, the `evaluate acceleration` comparison, or tests of these features. The package installs as `roboscope-kit` and imports as `roboscope_kit`. Use an existing Python 3.11+ virtual environment with NumPy 1.24 or newer.

From the repository root, install into the controller environment and verify the package with the same interpreter.

```bash
bash environment/setup-roboscope.sh
.venv/bin/python -c 'from importlib.metadata import version; from roboscope_kit import PolicyClient; print(version("roboscope-kit"))'
```

The local server/client tests require pytest and PyTorch in the same interpreter; the `dev` extra and Kit installer do not install PyTorch. After installing Kit into the RoboDojo environment below, reuse its existing PyTorch with `.venvs/robodojo/bin/python -m pytest -q tests/test_roboscope_policy.py`.

For an evaluation, also install into each distinct interpreter that runs the Kit policy server or client. Use the paths selected in your experiment configuration. A setup with separate reference policy and RoboDojo environments uses these commands.

```bash
bash environment/setup-roboscope.sh .venvs/reference-policy/bin/python
bash environment/setup-roboscope.sh .venvs/robodojo/bin/python
```

If `machine.sim_python` points to `.venvs/robodojo-cloth/bin/python`, pass that path in the second command. An installation in the controller is visible only to processes using that environment.

The installer pins Kit to `0.8.0b33`, checks `msgpack>=1.0.8,<2`, and verifies the installed NumPy, PyTorch, and CUDA package versions after installation. Its final output lists the interpreter, package versions, and imported policy classes. See [Concurrent evaluation](../docs/experiments/inference-acceleration.md) to check the configured services and launch a comparison.

## Check the RoboDojo installation

After installing RoboDojo, check the source revision and the simulator's installed package versions. These checks can run before starting Isaac Sim.

```bash
python3 environment/setup-benchmarks.py
.venvs/robodojo/bin/python -c 'from robouse_rsi.config.integrations.benchmark_runtime import validate_runtime; validate_runtime()'
```

On a GPU host, after reviewing and accepting the NVIDIA Omniverse license, run `.venvs/robodojo/bin/python environment/controller/smoke-unified.py sim` to exercise reset, step, and RGB rendering. The separate `.venv/bin/python environment/controller/smoke-unified.py models` check requires the optional unified model environment with CUDA, PyTorch, LeRobot, and OpenWAM installed.

The controller and simulator use separate interpreters. A compatible simulation environment can be specified via `--sim-python` or `ROBOUSE_RSI_SIM_PYTHON`. The fabric-specific installation entry `install-robodojo-cloth.sh` defaults to writing to `.venvs/robodojo-cloth`, and existing standard RoboDojo environments can also run fabric tasks.

## Directory reference

| Directory | Contents |
| --- | --- |
| [controller/](controller/) | Shared controller dependencies, native planner dependencies, and model and simulation check scripts |
| [benchmarks/](benchmarks/) | Dependencies, version snapshots, and RoboTwin compatibility scripts for each simulator |
| [policies/](policies/) | Dependencies of Pi0.5, LIBERO, and other reference policy services |
| [training/](training/) | Dependencies and checks for [conversation and trajectory export](../robouse_rsi/runtime/DATASETS.md) and [LoRA fine-tuning and evaluation](../docs/records/finetuning.md) |
| [sources/](sources/) | Model, benchmark, and fine-tuning framework upstream sources and fixed versions |
| [migrations/](migrations/) | Legacy RoboDojo and IsaacLab Patch and Recovery Tools |

The simulator's interpreter and software version are configured in [benchmark-runtimes.json](benchmarks/benchmark-runtimes.json), while upstream source code validation uses [benchmark-dependencies.json](sources/benchmark-dependencies.json). The supervision startup script loads service environment variables from the local `environment/env.sh` file, which is maintained by the user and excluded from version control and distribution packages.

When maintaining dependencies, modify the corresponding `*-requirements.in`. The environment with `*-overrides.txt` should include the constraint and regenerate `*-resolved.txt`. The installation script uses the parsed snapshot to restore the environment.

First, run `python3 environment/setup-benchmarks.py --prepare` to obtain a fixed version of RoboDojo source code and nested dependencies, and remove known historical patches in reverse order. If conflicts occur, the process will stop. Skipping `--prepare` will only perform a read check.
