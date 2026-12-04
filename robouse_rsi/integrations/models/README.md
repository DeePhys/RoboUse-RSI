# Model adapters

`loading.load_model()` loads the native model asynchronously from `config/integrations/policies.py`, and checks compatibility with declared benchmarks. The lifecycle contract is defined in `integrations/models/policy.py`, including methods `reset`, `update_obs`, `get_action`, and `close`.

Pi0.5, OpenWAM, and RoboTwin models are placed in this directory; files such as `observation.py` are converted to the required input format; `service.py` and `http.py` handle process or remote policy connections; `servers/` provides protocol server endpoints.

Model compatibility does not imply that any checkpoint can be executed for the task. Action representation is located in `robotics/representations/`, control algorithms in `robotics/motion/`, task loops and execution budgets are managed by Orchestration and Execution. RoboICL uses model services, demonstrations, and context selection, rather than loading native policy weights here.

## OpenWAM on RoboDojo

The adapter batches active environments in one inference call. For each arm it converts the environment-relative world pose into the robot base frame and packs XYZ, a 6D rotation and gripper opening into the 20-element dual-arm state. Predictions are absolute targets in that same frame. The adapter converts them back to environment-relative world poses before stepping RoboDojo.

During batch inference the adapter selects synchronous execution and disables the DiT cache, compilation and video decoding, including when the deployment YAML enables them.

## Registered model names

| Username | benchmark | Implement |
| --- | --- | --- |
| `pi05_libero_rlinf` | LIBERO-PRO | `pi05_libero.py` |
| `pi05_flash` | RoboDojo | `pi05_flash.py` |
| `pi05_openpi` | RoboDojo | `pi05_openpi.py` |
| `pi05_rlinf` | RoboDojo | `pi05_rlinf.py`; specify a weight of `59999` using `checkpoint_layout: interleaved` |
| `openwam` | RoboDojo | `openwam.py` |
| `pi05` | RoboCasa | `pi05.py` |
| `robotwin_pi05` | RoboTwin | `robotwin_pi05.py` |

The username and action format are defined by [config/integrations/policies.py](../../config/integrations/policies.py). The `icl` is marked as a workflow in the same deployment directory, assembled by `runtime.launch.policy.load_policy()`, and cannot be passed to `load_model()` which only accepts native models.

Preview the configuration from the project root directory without loading the model:

```bash
python -m robouse_rsi serve policy --config robouse_rsi/recipes/experiments/pi05_robocasa.yaml --dry-run
```

Modify the model configuration to specify the weight path and device before actual execution, and use the interpreter pre-installed with the model dependencies. See [Environment Installation](../../../environment/README.md) and [Configuration Startup](../../recipes/launch/README.md).

Reference RLinf/OpenPI and SAM3 are loaded separately in isolated processes. Fixed versions, no-agent downloads, and JAX checkpoint conversion are described in [Native Tool Session Guide](../../../docs/experiments/native-tool-setup.md).
