# Integrate external systems

This layer establishes a connection model and interfaces with the simulator, converting their protocols. The method configuration specifies services and roles, with components initiating calls according to a workflow, and the Runtime managing connections and resource release.

| Table of Contents/Files | Interface Responsibilities |
| --- | --- |
| [benchmarks/](benchmarks/README.md) | Environment creation, lifecycle, observation, control, scoring, and state snapshots for RoboDojo, RoboCasa, RoboTwin, LIBERO, and LIBERO-PRO |
| `benchmarks/references/robodojo/` | RoboDojo Exclusive Demonstration File Reading, Validation, and Conversion |
| [models/](models/README.md) | Load native models such as Pi0.5 and OpenWAM, convert observations, and serve policies over HTTP or RPC |
| `providers/` | Chat, Responses, Codex, Qwen requests, responses, and service sessions are adapted. |
| `transport/` | HTTP RPC, JSON RPC, Binary Inference Protocol, Primitive Remote Connection |
| [roboscope/](roboscope/service.py) | Integrate RoboScope policy session with the policy service and convert observations and actions |
| [hexashell/](hexashell/task_pack.py) | Create an import path-adapter copy of an external HexaShell task package, preserving the original files |
| `models/segmentation.py` | Optional SAM3 text segmentation service, providing evidence of center points in the mask |
| `benchmarks/control/dual_arm_*`, `position_ik.py` | RoboDojo native depth and dual-arm motion compatibility; does not handle exploration or publishing workflows |
| `configuration.py` | Interface Configuration and Endpoint Validation |
| `registry.py` | Adapter name to registered implementation mapping |

When adding a native benchmark, register the environment factory, codec, native dependency paths, and optional tools in the [benchmark directory](../config/integrations/benchmarks.py). The Python entry point for remote primitives is `robouse_rsi.execution.tools.remote.connect_tools`, and the communication protocol is implemented by `transport/json_rpc.py`. Process isolation for Python cells is managed by the [Execution kernel](../execution/code/kernel/isolation.py).

The service adapter follows `core.services.ServiceAdapter`. The model lifecycle follows `integrations.models.policy.PolicyModel`; benchmarks use their own session and codec to preserve native success criteria. Implementations are lazy-loaded, and importing modules does not start the model or simulator.

Do not implement memory selection, monitoring timing, or task loops here. Reuse common types and format validation instead; do not import `runtime`, `methods`, or CLI at this layer.

New basic steps for integration: implement the corresponding contract, register the loader or adapter name, and let the Runtime assemble the service and role. Simply registering the name does not complete the model and robot action conversion. See examples of built-in names and configurations in [Service Guide](../runtime/services/README.md), and the full hierarchy in [Architecture Explanation](../README.md).

Native tool sessions use `providers/native_session.py` to manage isolated processes, `native_worker.py` connects the Codex SDK to the MCP. `models/pi05_rlinf.py` provides a reference for Pi0.5 loading and explicit checkpoint ordering; `transport/local_adapter.py` provides a generic process/RPC boundary for services like SAM3; `benchmarks/robodojo/steppable.py` adapts the steppable benchmark package. See the [Native Tool Session Guide](../../docs/experiments/native-tool-setup.md) for actual configuration and limitations.

`providers/file_relay.py` is the interface for the shared directory model, and `transport/file_exchange.py` provides atomic message writing. Workers are launched by the Runtime and can utilize existing model adapters. Requests and responses are associated in order of session/invocation, with real provider evidence returned to a unified experiment log.
