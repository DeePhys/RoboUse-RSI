# Quick start

## Replay a recorded episode

To replay a bundled trajectory, run this command from the repository root. You only need Python 3.

```bash
python3 -m http.server 8092 --bind 127.0.0.1 --directory website/static
```

Open `http://127.0.0.1:8092/ui/` and select **HexaShell → Pick Up Scissors**. Drag the timeline to see the camera image, generated code, and tool results at each step. The final frame shows the score reported by the environment.

## Run your first episode

In this example, RoboICL generates actions directly for the RoboDojo `align_blocks` task. Use a Linux machine with an Isaac Sim 5.1-compatible NVIDIA RTX GPU, Python 3.10+, Git, uv, and a signed-in Codex CLI. Model calls count toward the signed-in account’s quota. [Environment setup](../environment/README.md)

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[runtime]'
bash environment/install.sh --env robodojo
python -m robouse_rsi assets robodojo --task align_blocks
```

After accepting the NVIDIA Omniverse license, run `export OMNI_KIT_ACCEPT_EULA=YES` in the terminal that will run the simulator. Then launch the example and open the viewer.

```bash
python -m robouse_rsi launch --config robouse_rsi/recipes/launch/roboicl_quickstart.yaml
python -m robouse_rsi ui ./runs/quickstart
```

When scoring finishes, the terminal prints `scored:` and the run directory. Open `http://127.0.0.1:8765` to inspect the initial observation, executed actions, and final score. The example allows 10 control steps. Remove `max_steps` from the recipe to use the full task budget. [Launch recipe](../robouse_rsi/recipes/launch/roboicl_quickstart.yaml) · [Trajectory viewer](../robouse_rsi/ui/README.md)
