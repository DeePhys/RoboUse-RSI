# Runtime services and infrastructure

Runtime starts experiments and manages the resources owned by each run, including environment sessions, service instances, and output files. Runners implement the interfaces in [Core](../core/README.md). Workflows in [Orchestration](../orchestration/README.md) decide when to invoke them.

| Code Group | Responsibilities |
| --- | --- |
| [services/](services/) | Start and close service instances, route calls, manage sessions, and handle cancellation. See [file relay](services/file_relay.py) for file-based transport. |
| [launch/](launch/) | Allocate run directory, start experiment, manage processes and ports. The pre-defined experiments in the UI are started/stop via [experiments.py](launch/experiments.py). |
| [runners/](runners/) | Provide the runtime context required for the four workflow types: Agent, episode, action block, and window supervision. |
| `hosts/` | The combination boundary of the simulation main thread and benchmark lifecycle, with methods attached to the native environment |
| `validation/` | Pre-start asset, camera, code strategy, and supervision configuration checks |
| [recording/](recording/) | Write the episode, save evidence, attachments, and video, and organize existing records |
| `datasets/` | Export model conversations, executed robot trajectories, and their associated images |
| [artifacts.py](artifacts.py) | Save array snapshots for actuators and exploration workflows, supporting reference-based restoration |

`hosts` are composite boundaries, so they can reference methods and subsystems. Ordinary algorithms, memory storage, and workflows cannot directly operate the simulation through this. Each host retains its native initialization/evaluation semantics; the caller must use the corresponding environment's reset and evaluation protocol.

The `ServiceRuntime` defaults to waiting up to 30 seconds for incoming calls; if the timeout is exceeded, it sends a cancellation signal and throws an error. It does not forcibly terminate any Python threads. The model API and adapter must also have their own timeouts.

By default, logs are stored under `runs/` at the external asset root. The recording configuration controls which conversations and trajectories are exported to a separate dataset. To trace a recorded action or locate an export, follow [Inspect a failed episode and export its records](../../docs/records/inspect-episodes.md).

[Services](services/README.md) · [Experiment records](RECORDING.md) · [Dataset export](DATASETS.md) · [Naming](NAMING.md) · [Architecture](../README.md)
