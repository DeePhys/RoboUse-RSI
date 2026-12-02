# Shared policy services and concurrent evaluation

Multiple RoboDojo experiments can share one policy process. Run `compare` to measure wall-clock time, throughput, and task success on the same set of tasks under two conditions. The first runs episodes sequentially and loads the policy separately for each experiment. The second runs episodes concurrently and shares the policy. Both use the same transport. [RoboScope Kit](https://github.com/MINT-SJTU/RoboScope-Kit)

## Installation

Set up the controller, policy, and RoboDojo simulator before installing the transport. The integration pins `roboscope-kit==0.8.0b33`. The source fallback is `packages/roboscope-kit` at commit `9174d1b6fb557c0285deb4b3d7d28cc66e2f4ba4`. [Environment setup](../environment/README.md)

From the repository root, install the transport into each interpreter used by your experiment.

```bash
bash environment/setup-roboscope.sh
bash environment/setup-roboscope.sh .venvs/reference-policy/bin/python
ROBOUSE_RSI_SETUP_NATIVE_FFMPEG=1 bash environment/setup-roboscope.sh .venvs/robodojo/bin/python
```

Default uses `.venv/bin/python`. The script requires an existing virtual environment, installing Kit with `--no-deps` only if it is missing, and checking that the versions of Torch, torchvision, NumPy, Triton, and NVIDIA packages have not changed. FFmpeg options are only linked to the existing `imageio-ffmpeg` binary if the executable is missing.

Simulation and task scoring are executed by the RoboDojo host of RoboUse-RSI. The Kit's transmission components are installed here, using the existing simulator.

## What the comparison measures

Both groups use the same Kit RPC, policy weights, and method settings.

| Conditions | Scheduling | Policy Lifecycle |
| --- | --- | --- |
| `off` | Sequentially one by one | Each VLA-required experiment starts its own policy service |
| `on` | bounded concurrency | Each method phase shares a Pi0.5 service |
| `compare` | Two paired groups, with group order alternating between methods | Use the above settings separately |

Two groups simultaneously change their lifecycle and scheduling methods, while RPC remains unchanged. The `workers`, `policy_workers`, and `sam3_workers` are set based on available GPU memory. If the machine can only accommodate one simulator, both groups' simulation portions will execute sequentially.

Each episode is independently maintained for task instructions, random states, reset, and request identifiers, with actions executed in order within the same episode. Whether batch requests are vectorized depends on the model backend.

## Configure methods and resources

Fill in the interpreter, service, and asset paths for the current machine in `runs/acceleration-config.json`. The file `robouse_rsi/config/experiments/acceleration_8methods.local.json` can serve as a starting point for external asset directories.

| Configuration | Content |
| --- | --- |
| `output` | Unused result directory |
| `cases` | Clear task, seed, and layout |
| `machine` | Interpreter, Model Service, Assets, Port, Model and Inference Levels |
| `machine.benchmark_root` | Root directory of RoboDojo source code containing `env/global_configs.py` and `third_party/IsaacLab` |
| `machine.data_root` | Simulation asset root directory; do not confuse with model weight directory |
| `policy` | `pi05_rlinf` and settings such as checkpoint, tokenizer, and action ordering |
| `max_steps` | Control Step Limit |
| `case_timeout_seconds / startup_timeout_seconds` | Trajectory and Service Start Timeout |

Pi0.5 `59999` action sequence configuration see [Reference Model Guide](native-tool-setup.md). The two comparison groups must maintain identical weights, precision, tools, SAM3 device, prompts, memory, task, seed, and budget.

The runner supports specific configurations for eight methods. Only configurations that call a VLA use the shared Pi0.5 service. For methods driven entirely by LLMs or generated code, a change in throughput cannot establish that external LLM inference is faster. [Method guides](../robouse_rsi/methods/README.md)

EMERGE uses the `emerge_policy_robodojo.yaml` validation recovery preset; EmbodiedEVO uses a single Playground attached to RoboDojo without automatically arranging full freeze and testing. Bodies can be reset in the same scene, but fabrics and fluids do not support snapshot reset. When comparing other workflows, both sets of configurations must be modified simultaneously.

## Run and resume an evaluation

```bash
python -m robouse_rsi evaluate acceleration --config runs/acceleration-config.json --acceleration compare --dry-run
python -m robouse_rsi evaluate acceleration --config runs/acceleration-config.json --acceleration compare
```

Use `--dry-run` to check method dependencies, Isaac packages, FFmpeg, and source code paths in the selected interpreter. Set the number of concurrent processes to the available idle GPU capacity before starting the model and simulation.

Run a single condition using `--acceleration on` or `--acceleration off`, and specify a separate `--output`. The CLI overrides configuration; omitted values default to `compare`. In YAML, must specify a string `acceleration: "on"` or `"off"` to avoid being interpreted as a boolean. Both modes require the Kit to be installed.

```bash
python -m robouse_rsi evaluate acceleration --config runs/acceleration-config.json --resume
python -m robouse_rsi evaluate acceleration --report runs/<comparison-output>
```

Recovery requires an effective configuration, mode, and output directory consistent with the original run, preserving completed tasks. Changes to mode or parameters should use the new directory. The `--report` option reads previously recorded modes and cannot overwrite them or the output; independent runs do not automatically pair.

## Interpret the report

Report task success rate, execution status, actual steps controlled, model invocation count, and wall-clock time. A task that completes normally and receives a score is still considered a successful execution; tasks that timeout, have strategy errors, lack recorded observations, or fail to meet the control condition cannot be used as valid timing samples for success.

Single-condition runs preserve `acceleration`, `requested_modes`, and `single_mode_run`, without filling in the paired acceleration factor. Recovered comparisons retain task results but disable acceleration reporting, as the interrupted time is not continuous for paired measurements. Model requests for retries do not replay robot actions; retry time is included in the total time. Unavailable tokens are retained with unknown usage.

If the actual number of steps or call counts differs between two groups, the corresponding workload differences should also be explained. Differences in cold start, model loading, policy requests, simulation execution, and total time should be reported separately; it should not be concluded that a system is faster simply because one group failed earlier.
