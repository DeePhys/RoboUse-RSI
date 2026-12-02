# Tool interfaces for agents

The tool module responds to "which capabilities can be called, and whether parameters are valid." It does not load a benchmark, does not own an environment, and does not run an episode or intervene in the loop.

| File | Responsibilities |
| --- | --- |
| `shell_registry.py`, `shell_protocol.py` | Shell command contract, parameter parsing, and optional task tool loading; receives injected EpisodeAPI without starting simulation |
| `robot_cells.py`, `robot_cell_schema.py` | Python cell tool entry point and parameter contract; executor located at `execution/code` |
| `context.py`, `knowledge.py` | Working context and knowledge operations, using injected storage and permissions |
| `access.py`, `delegation.py` | Role tool visibility range, parameter declaration and registration for delegate tools. Construction and invocation of sub Agents see [Delegate Assembly](../../orchestration/assembly/delegation.py) |
| `capabilities.py` | General Capability Registration and JSON Schema Validation, with handling of injected processing functions saved |
| `registry.py` | Current environment: Public RPC operation whitelist and name mapping |
| `api.py` | ModelAPI: Call the injection service after validating parameters |
| `validation.py` | Tool-specific semantics, such as gripper open/close/hold with a [-1, 1] value range |
| `probe.py`, `sensors.py` | Read state, image, and pixel back-projection interface |
| `primitive.py` | Movement, rotation, gripper, and plan execution interfaces |
| `policy.py` | The policy continues to execute within the bounded recovery window. |

The general registry can provide direct actions, perception, primitives, and policy delegation. The handling functions are injected during the assembly phase and are scheduled by the calling context.
`ModelAPI(service=...)` is the environment public capability interface, connected by the caller; `call_cosmos` is an existing wire name that can be integrated with different policies, and does not imply it is limited to calling Cosmos.

Client rejects non-finite numeric, boolean/string coordinates, invalid claw values, and negative/non-integer pixel values. Server still handles actual motion limits, remaining budget, and permission checks.
Different gripper value domains for different action protocols may vary: the RPC tool uses [-1, 1], while native dual-arm actions use [0, 1]. They should not share a protocol-agnostic conversion function.

Directly connect to the remote primitive service:

```python
from robouse_rsi.execution.tools.remote import connect_tools
from robouse_rsi.execution.tools import PrimitiveTools

api = connect_tools("http://127.0.0.1:8420")
# api.state() or PrimitiveTools(api).nudge([0, 0, 0.01])
```

`PrimitiveTools`, `PolicyTools`, `ProbeTools`, and `SensorTools` all receive a pre-built API and do not connect to external systems themselves.

How to add capabilities to `allowed_tools`, set policy delegation budget, see [Workflow and Agent Collaboration](../../orchestration/README.md); connection and session settings see [Service Guide](../../runtime/services/README.md).

Two code control reference presets are available at [HexaShell](../../methods/hexa_shell/README.md) and [PyRUA-Lean](../../methods/pyrua_lean/README.md). The public workflow is in `orchestration`, code sessions and timeouts in `execution/code`, and recording in `runtime`; the method directory provides configuration and special mechanisms.

The default shell only loads general commands. Task-specific tools, which are preloaded via `python -m robouse_rsi assets task-pack robodojo-shell`, are available on-demand and are stored outside the core package. After downloading, explicit configuration of `source_root` is required to load them. These tools still receive the RoboUse-RSI EpisodeAPI, which is scheduled by the same execution flow.
