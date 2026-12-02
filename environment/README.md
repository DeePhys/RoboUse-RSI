# Environment setup

Run the installation commands from the repository root. Replaying a bundled episode requires only Python 3. To run a robot task, install the simulator and policy for your experiment. [Replay a recorded episode](../docs/quickstart.md#replay-a-recorded-episode)

First, install the basic Python packages using the quick start guide, then select the components required for your experiment. For example:

```bash
bash environment/install.sh --env robodojo
bash environment/install.sh --env robocasa --policy openwam
```

Optional benchmarks are `robodojo`, `robotwin`, `robocasa`, and `libero-pro`. The standalone policy installation can be run with `bash environment/install.sh --policy openwam`, with the default service interpreter set to `.venvs/openwam/bin/python`. The installation uses the upstream-recommended CUDA 12.8 PyTorch wheel, requiring compatible NVIDIA drivers and C compiler. An OpenWAM environment with a running RoboUse-RSI service can be verified and reused by adding `--openwam-python /path/to/bin/python` to the installation command, and in the experiment configuration, set the policy service interpreter to the same path. In model configuration, use `openwam_root` to specify the source directory containing `configs/deploy.yaml`. Benchmarks and policies are installed separately, and during runtime, an adapter and weights matching the action space of the specified benchmark must be selected.

Add `--sources-only` to fetch source code without installing dependencies. The installer checks out the commits listed in the manifest and reuses matching checkouts under `third_party/`, including symbolic links. It reports revision mismatches and preserves the existing checkout. RoboDojo’s nested dependencies use the revisions pinned upstream.

| Purpose | Installation Entry | Default Environment |
| --- | --- | --- |
| Controller and Pi0.5, OpenWAM Component Models | `bash environment/install-unified.sh` | `.venv`, Python 3.12 |
| RoboDojo Rigid Body and Fabric Simulation | `bash environment/install.sh --env robodojo` | `.venvs/robodojo`, Python 3.11 / Isaac Sim 5.1 |
| RoboTwin Simulation | `bash environment/install.sh --env robotwin` | `.venvs/robotwin`, Python 3.10, cuRobo compilation requires CUDA 12.1 nvcc |
| RoboCasa v0.2 Simulation | `bash environment/install.sh --env robocasa` | `.venvs/robocasa`, Python 3.10, requires v0.2 assets |
| LIBERO-PRO Simulation and Reference Strategy | [Installation and Startup](../docs/libero-pro.md) | `.venvs/libero-pro` and `.venvs/libero-policy` |
| Standalone Pi0.5 policy service | `bash environment/install-pi05.sh` | `.venvs/pi05`. Reuses the installed controller environment and requires the FlashVLA source checkout. |
| RoboScope inference transport | `bash environment/setup-roboscope.sh /path/to/venv/bin/python` | Installs into an existing environment. Defaults to `.venv`. |

Model weights and task assets are prepared separately, and can be specified via the `ROBOUSE_RSI_ASSETS` environment variable to point to the root directory of assets. Configuration for model services is detailed in [Native Tools and Policy Services](../docs/native-tool-setup.md).

## Check the RoboDojo installation

The following commands check the pinned source revision, model components, and simulation machine. The latter two require corresponding environment and GPU.

```bash
python3 environment/setup-benchmarks.py
.venv/bin/python environment/controller/smoke-unified.py models
.venvs/robodojo/bin/python environment/controller/smoke-unified.py sim
```

Model checking uses a small random-initialized model and the OpenWAM component. Simulation checking covers reset, step, render, and RGB cameras. Running the full task also requires preparing scene assets and accepting NVIDIA licensing.

The controller and simulator use separate interpreters. A compatible simulation environment can be specified via `--sim-python` or `ROBOUSE_RSI_SIM_PYTHON`. The fabric-specific installation entry `install-robodojo-cloth.sh` defaults to writing to `.venvs/robodojo-cloth`, and existing standard RoboDojo environments can also run fabric tasks.

## Directory reference

| Table of Contents | Content |
| --- | --- |
| [controller/](controller/) | Shared controller dependencies, native planner dependencies, and model and simulation check scripts |
| [benchmarks/](benchmarks/) | Dependencies, version snapshots, and RoboTwin compatibility scripts for each simulator |
| [policies/](policies/) | Dependencies of Pi0.5, LIBERO, and other reference policy services |
| [training/](training/) | Dependencies and checks for [training data export](../robouse_rsi/runtime/DATASETS.md) and [LoRA fine-tuning and evaluation](../docs/finetuning.md) |
| [sources/](sources/) | Model, benchmark, and fine-tuning framework upstream sources and fixed versions |
| [migrations/](migrations/) | Legacy RoboDojo and IsaacLab Patch and Recovery Tools |

The simulator's interpreter and software version are configured in [benchmark-runtimes.json](benchmarks/benchmark-runtimes.json), while upstream source code validation uses [benchmark-dependencies.json](sources/benchmark-dependencies.json). The supervision startup script loads service environment variables from the local `environment/env.sh` file, which is maintained by the user and excluded from version control and distribution packages.

When maintaining dependencies, modify the corresponding `*-requirements.in`. The environment with `*-overrides.txt` should include the constraint and regenerate `*-resolved.txt`. The installation script uses the parsed snapshot to restore the environment.

First, run `python3 environment/setup-benchmarks.py --prepare` to obtain a fixed version of RoboDojo source code and nested dependencies, and remove known historical patches in reverse order. If conflicts occur, the process will stop. Skipping `--prepare` will only perform a read check.
