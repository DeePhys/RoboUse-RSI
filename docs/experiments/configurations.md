# Choose an experiment configuration by benchmark

Choose the task set first, then a policy and checkpoint compatible with the robot’s action space. For a first run, try the RoboDojo block-alignment task. [Quick start](../quickstart.md)

## RoboDojo

| Method | How actions are generated |
| --- | --- |
| [HarnessVLA](../../robouse_rsi/methods/harness_vla/README.md) | The planner can delegate actions to a policy. Configure a policy service with weights compatible with RoboDojo. |
| [RoboICL](../../robouse_rsi/methods/robo_icl/README.md) | The model generates actions from observations and in-context examples. |
| [HexaShell](../../robouse_rsi/methods/hexa_shell/README.md) | The model writes control code using the available robot tools. |

## RoboCasa365

The repository installer provisions RoboCasa v0.2. To run the 365 tasks, supply a compatible RoboCasa365 installation, its assets, task split, and an OpenWAM checkpoint trained for that action space. For Composite-Seen, select the task list and scene split from the RoboCasa365 installation.

For RoboCasa recovery and replay using the Cosmos controller, install the `cosmos_policy` package with its controller configuration or set `COSMOS_POLICY_SRC` to a Cosmos Policy checkout.

## RoboTwin 2.0

For paired evaluations, use the same task configuration, seed source, evaluation seed and episode index. The evaluation seed selects a set of scenes. The zero-based episode index selects a scene that passed the expert check. The host uses that scene's seed when choosing the instruction.

With `--seed-source cache`, check the cache's `seed_base` before comparing results. The LingBot caches use 10,000. With `--seed-source expert`, the host runs the expert check starting at `100000 * (1 + seed)` by default. These settings can select different scenes for the same episode index.

Each policy call returns one action chunk. The host executes up to `--pi0-step` actions per call (default 50) and stops on success or at the episode's control-step limit. Run `python -m robouse_rsi serve robotwin --help` for service options. On RTX 5090 systems where OIDN reports an invalid handle, set `ROBOTWIN_RT_DENOISER=optix` when using a RoboTwin runtime that supports this setting.

## LIBERO-PRO

The [included LIBERO-PRO recipe](libero-pro.md) runs a single episode with a native Codex session, GPT-6 Astra at low effort, and the `pi05_libero130_fullshot` weights. It defaults to `libero_object_swap`, task 2, seed 0. To select the ten-task swap suite, set `services.environment.settings.settings.suite` to `libero_10_swap` in your copy. The native-session adapter in this recipe supports Codex only.

## Install the environment

Run the installation commands from the root directory of the repository. See the interpreter path and dependencies in [Environment Installation](../../environment/README.md).

| Environment | Installation command | Version and Runtime Requirements |
| --- | --- | --- |
| RoboDojo | `bash environment/install.sh --env robodojo` | Use a fixed version of the source code and Isaac Sim 5.1. Download the scene assets for the task. |
| RoboTwin 2.0 | `bash environment/install.sh --env robotwin` | Compile cuRobo using nvcc with CUDA 12.1. |
| RoboCasa v0.2 | `bash environment/install.sh --env robocasa` | Install the combination of RoboCasa 0.2.0, robosuite 1.5.1, and MuJoCo 3.2.6. Run RoboCasa365 Composite-Seen separately, requiring additional preparation of 365 version code, assets, task list, and scene partitioning. |
| LIBERO-PRO | `bash environment/install.sh --env libero-pro` | MuJoCo 3.3.0, the `libero_10_swap` package contains 10 tasks. |
| OpenWAM | `bash environment/install.sh --policy openwam` | After installing the policy service, select a checkpoint based on the benchmark's observations and action interface. |
