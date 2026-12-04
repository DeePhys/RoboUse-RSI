# Quick start

## Install and preview

Start in a Linux shell with Git and Python 3.10 or newer. If you already have a checkout, run the remaining commands from its root.

```bash
git clone https://github.com/DeePhys/RoboUse-RSI.git
cd RoboUse-RSI
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[runtime]'
python -m robouse_rsi methods list
python -m robouse_rsi launch --config robouse_rsi/recipes/launch/roboicl_quickstart.yaml --dry-run
```

The method list includes `robo_icl`. The preview prints the working directory and the expanded command, including `icl align_blocks`, `--shots 0`, and `--max-steps 10`. Both commands work before you install a simulator or sign in to a model service.

## Run your first episode

Continue in the same checkout with the controller environment active. The example needs a Linux machine with an Isaac Sim 5.1-compatible NVIDIA RTX GPU and driver, uv on your PATH, and a signed-in Codex CLI with access to the selected planner model. The zero-shot policy uses the task instruction and live observations. You can run it without downloading a VLA checkpoint or expert demonstrations. [Isaac Sim 5.1 requirements](https://docs.isaacsim.omniverse.nvidia.com/5.1.0/installation/requirements.html) · [Install uv](https://docs.astral.sh/uv/getting-started/installation/) · [Install and sign in to Codex CLI](https://developers.openai.com/codex/cli/)

1. Check the GPU and tools, then install the simulator and prepare the exact layout used by the recipe.

   ```bash
   nvidia-smi
   uv --version
   codex login status
   bash environment/install.sh --env robodojo
   python -m robouse_rsi assets robodojo --task align_blocks --seed 0 --layout 0
   ```

   The installer creates `.venvs/robodojo` with Python 3.11. Asset preparation prints `PREPARED` and the scene data directory. To choose that directory yourself, set `ROBOUSE_RSI_DATA_ROOT` before preparing assets and keep it set for the run. [Environment setup](../environment/README.md)

2. Run the episode preflight. Passing `dry_run=true` to RoboICL checks the interpreters, pinned sources and scene assets, and probes a local policy port. The report includes `sim_python`, `layout_file` and `asset_preflight`.

   ```bash
   python -m robouse_rsi launch --config robouse_rsi/recipes/launch/roboicl_quickstart.yaml --set dry_run=true
   ```

   If the report points to a missing layout, compare its data root, task, seed and layout with the asset preparation command. If the model service is unavailable, check the Codex login and model access under the account that will run the episode.

3. After reviewing and accepting the NVIDIA Omniverse license, set the EULA variable and launch. This step uses the GPU and makes model calls against the signed-in account.

   ```bash
   export OMNI_KIT_ACCEPT_EULA=YES
   python -m robouse_rsi launch --config robouse_rsi/recipes/launch/roboicl_quickstart.yaml
   ```

4. When the terminal prints `scored:` and a run directory, open the viewer. A scored episode can have a failed task verdict, particularly with this short budget.

   ```bash
   python -m robouse_rsi ui ./runs/quickstart
   ```

   Open `http://127.0.0.1:8765`, select the episode, and inspect the camera observations, actions and task score. For a remote run, forward the viewer port to your browser. [Remote viewer](../robouse_rsi/ui/README.md#remote-access) · [Inspect episode records](records/inspect-episodes.md)

To use the full task budget, remove `options.max_steps` from a copy of the recipe. To choose another task, update the task argument and prepare assets for the same task, seed and layout. [Launch recipe](../robouse_rsi/recipes/launch/roboicl_quickstart.yaml) · [Experiment guides](README.md#run-experiments)
