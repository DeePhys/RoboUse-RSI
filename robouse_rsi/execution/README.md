# Execution: policies and code

Execution converts tool requests, control programs, or policy outputs into robot actions. Executors run according to tool permissions and action budgets. Actual execution status and anomalies can be viewed from feedback, and task completion can be assessed via evaluators or environment results.

| Table of Contents | Responsibilities |
| --- | --- |
| `actions/` | Candidate action execution, capability invocation, and actual step accounting |
| `policies/` | VLA/WAM binding, limited-budget rollout, failure feedback |
| `policies/action_dialogue.py` | Common execution mechanism for model-generated action blocks, execution confirmations, and decision-making for the next round |
| `policies/model_session.py` | Session state and lifecycle of model policies |
| `policies/icl/` | Integrate action dialogue into ICL rollout; demonstrate and anchor rules in `methods/robo_icl` |
| `code/shell/` | Persistent shell session and robot command execution |
| `code/kernel/` | Isolate persistent Python worker, RPC, timeout, stop, and resource cleanup |
| `code/session.py` | General Persistent Code Session, Program Output, Knowledge Access and Execution Budget |
| `code/dialogue/` | Code dialogue execution interface, program execution, and sandbox |
| `code/native/` | Bridge between native simulation and independent code execution processes |
| `code/cells/` | Robot cells assembly, evidence capture, and host integration |
| `code/primitives/` | Robot API and parameter/result contract that are visible to code |
| `code/presentation/` | Generate model documentation and task inputs from actual code API |
| [recovery/](recovery/) | Execute repair plan, reduce action budget, and hand control back to strategy |
| `skills/` | Bounded Policy Skill Invocation and Feedback |
| `tools/` | Tool registration, parameter validation, and injection handling functions |

[EpisodeRunner](../runtime/runners/episode.py) coordinates action proposals, evaluation, and recovery; [ActionChunkRunner](../runtime/runners/action_chunks.py) manages the decision epochs for action chunks. Policy rollout for single-environment and batch environments is detailed in [PolicyRollout](policies/rollout.py).

Understanding persistent code execution can begin from `code/session.py` or `code/kernel/host.py`. PyRUA-Lean and HexaShell share session management, each defining interfaces visible to the model. To adjust selective feedback in PyRUA-Lean or the robot API in HexaShell, enter the respective method pages.

Model and benchmark integration is in Integrations, public perception and motion algorithms in Robotics. Local retries in code belong to the executing program; when a model generates the next piece of code, it is determined by Orchestration or a specific Method. Services, logging, and process startup facilities are shared by Runtime.

[Overall Architecture](../README.md) · [Robot Capabilities](../robotics/README.md) · [Tool Contracts](tools/README.md) · [Method Assembly](../methods/README.md)
