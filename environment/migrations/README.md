# Upgrade an existing RoboDojo environment

If your RoboDojo or IsaacLab source code has been patched with an older version, run the following command in the repository root directory. For a fresh installation, please select a benchmark as specified in [Environment Installation](../README.md).

```bash
python3 environment/setup-benchmarks.py --prepare
```

[Migration script](restore-benchmark-sources.py) first checks relevant files, identifies two old service files by SHA-256, restores them to a fixed version, then applies a reverse patch to remove the other three modifications. If the source code contains additional changes, the script will stop; please first check the differences in the third-party directory. Directories that have been successfully migrated can be run again.

| Old patch | Existing implementation |
| --- | --- |
| RoboDojo History Service Compatibility | `robouse_rsi/integrations/benchmarks/robodojo/factory.py` injects the client and sets resource and output paths. `control/robodojo_execution.py` and `observations/robodojo_capture.py` handle actions and observations. `robouse_rsi/evaluation/runners/robodojo.py` binds the rollout and records failures. |
| `isaaclab-disable-hang-dialog.patch` | `robouse_rsi/runtime/hosts/kit_args.py` provides default startup parameters and respects explicitly set user configurations. |
| `isaaclab-sim6.patch` / `robodojo-sim6.patch` | Use a separate Python 3.11 / Sim 5.1 environment; Sim 6 is not supported. |

After the upgrade, action, observation, and startup parameters are processed by the RoboUse-RSI module corresponding to the table above.
