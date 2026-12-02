# Runtime services and infrastructure

The Runtime is responsible for initiating experiments, providing runtime context for workflows, connecting environments, and recording results. Agent decision-making, workflow, and stage design are detailed in [Orchestration](../orchestration/README.md).

| Code Group | Responsibilities |
| --- | --- |
| [services/](services/) | Service registration, invocation, session management, and cancellation. File relay implemented in [file_relay.py](services/file_relay.py) |
| [launch/](launch/) | Allocate run directory, start experiment, manage processes and ports. The pre-defined experiments in the UI are started/stop via [experiments.py](launch/experiments.py). |
| [runners/](runners/) | Provide the runtime context required for the four workflow types: Agent, episode, action block, and window supervision. |
| `hosts/` | The combination boundary of the simulation main thread and benchmark lifecycle, with methods attached to the native environment |
| `validation/` | Pre-start asset, camera, code strategy, and supervision configuration checks |
| [recording/](recording/) | Write the episode, save evidence, attachments, and video, and organize existing records |
| `datasets/` | Export eligible interactions as training data and reference assets |
| [artifacts.py](artifacts.py) | Save array snapshots for actuators and exploration workflows, supporting reference-based restoration |

`hosts` are composite boundaries, so they can reference methods and subsystems. Ordinary algorithms, memory storage, and workflows cannot directly operate the simulation through this. Each host retains its native initialization/evaluation semantics; the caller must use the corresponding environment's reset and evaluation protocol.

The `ServiceRuntime` defaults to waiting up to 30 seconds for incoming calls; if the timeout is exceeded, it sends a cancellation signal and throws an error. It does not forcibly terminate any Python threads. The model API and adapter must also have their own timeouts.

By default, logs are stored under `runs/` at the external asset root. Training data is exported to a separate dataset according to the recording configuration. The viewer reads the same run records to display model, policy, environment, and runtime interactions. See the guides below for directory layouts and recording options.

[Services](services/README.md) · [Experiment records](RECORDING.md) · [Training data](DATASETS.md) · [Naming](NAMING.md) · [Architecture](../README.md)
