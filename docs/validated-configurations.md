# Choose an experiment configuration by benchmark

Choose the task set first, then a policy and checkpoint compatible with the robot’s action space. The configurations below come from specific evaluations or recorded demonstrations. For a first run, try the RoboDojo block-alignment task. [Quick start](quickstart.md)

## RoboDojo

| Method | Model and Execution Method | Tasks and Results |
| --- | --- | --- |
| HarnessVLA | GPT-6 Astra plans through Codex with high reasoning effort. The VPP2 policy uses `joint2b_s100000`. | 246 scored episodes across 12 Generalization Random tasks. [Action budgets and per-episode data](evaluation/robodojo.md) |
| RoboICL | GPT-6 Astra generates actions directly | Example of folding clothes executed 60 steps, task failed. [Episode record](../website/static/ui/recordings/fold_clothes/episode.json) |
| HexaShell | GPT-6 Astra generates control code | The scissors example executed 44 steps and succeeded. [Episode record](../website/static/ui/recordings/scissors_pickup/episode.json) |

## RoboCasa365

Compare methods using per-task results for all 16 **Composite-Seen** kitchen tasks. To inspect a policy call, replay the HarnessVLA coffee preparation episode. On seed 12, the planner called OpenWAM and the robot completed the task in 925 steps. The recording omits the planner version and checkpoint revision. [Per-task results](evaluation/robocasa365.md) · [Coffee preparation episode](../website/static/ui/recordings/prepare_coffee/episode.json)

## LIBERO-PRO

To reproduce the HarnessVLA `libero_10_swap` evaluation, use the π₀.₅ checkpoint `pi05_libero130_fullshot` and configure GPT-6 Astra through the Responses API with low reasoning effort. Select the backend in the example configuration. Scored episodes exist for this setup, but the batch success rate has yet to be published. [Configuration and launch](libero-pro.md)

## Install the environment

Run the installation commands from the root directory of the repository. See the interpreter path and dependencies in [Environment Installation](../environment/README.md).

| Environment | Installation command | Version and Runtime Requirements |
| --- | --- | --- |
| RoboDojo | `bash environment/install.sh --env robodojo` | Use a fixed version of the source code and Isaac Sim 5.1. Download the scene assets for the task. |
| RoboTwin 2.0 | `bash environment/install.sh --env robotwin` | Compile cuRobo using nvcc with CUDA 12.1. |
| RoboCasa v0.2 | `bash environment/install.sh --env robocasa` | Install the combination of RoboCasa 0.2.0, robosuite 1.5.1, and MuJoCo 3.2.6. Run RoboCasa365 Composite-Seen separately, requiring additional preparation of 365 version code, assets, task list, and scene partitioning. |
| LIBERO-PRO | `bash environment/install.sh --env libero-pro` | MuJoCo 3.3.0, the `libero_10_swap` package contains 10 tasks. |
| OpenWAM | `bash environment/install.sh --policy openwam` | After installing the policy service, select a checkpoint based on the benchmark's observations and action interface. |
