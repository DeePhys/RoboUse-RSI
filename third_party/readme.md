# External dependencies

`third_party/` contains third-party source code for models, simulation, and evaluation environments, data processing, and model training tools. The implementations and configurations for the eight reference methods are located at [robouse_rsi/methods](../robouse_rsi/methods/README.md).

| Purpose | Dependencies |
| --- | --- |
| Simulation and Evaluation | RoboDojo, RoboTwin, RoboCasa, robosuite, LIBERO, LIBERO-PRO, and their corresponding physical, planning, and environment adaptation libraries |
| Model and Inference | OpenWAM, π0.5 (FlashVLA, OpenPI, and RLinf inference interfaces), SAM3 |
| Model fine-tuning | LLaMA-Factory |

Prepare the source code for the benchmark and strategy to be run. For example, `bash environment/install.sh --env robotwin --sources-only` will retrieve a fixed version of RoboTwin and cuRobo, reusing an existing checkout if one already exists. See the [environment configuration](../environment/README.md) for the full installation command; model weights and data are managed by the [asset list](../assets/manifests/).

Original author, version, license, and compatibility scope for the integrated method are detailed in [Third-party License Information](../THIRD_PARTY_NOTICES.md).
