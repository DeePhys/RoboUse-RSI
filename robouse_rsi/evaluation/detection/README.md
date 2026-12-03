# Detection and diagnostics

Detection is responsible for assessing the current state, events, or action risks; it does not handle initiating model services, executing actions, or writing to memory.

| File | Responsibilities |
| --- | --- |
| `../verification/subgoal.py` | `SubgoalVerifier` uses observations and tool feedback from `DecisionInput` to return a verdict (`passed/failed/unknown`) and supporting evidence. The workflow handles recovery counts and stopping. |
| `types.py` | `DetectionInput → DetectionOutput`; conclusions, risks, confidence, and call status are expressed separately. |
| `pipeline.py` | `DetectorMonitor` connects detectors to the `MonitorPipeline`, generating recommendations for workflow processing; supports off/passive/active modes. |
| `screener.py` | Telemetry rules and risk screening for the injection model. |
| `vlm.py` | Diagnose a confirmed failure. The return status indicates whether the diagnostic call completed. |
| `telemetry.py` | From telemetry indicating stalled computation, empty grasp, etc. observations. |
| `action_tracking.py` | Compute tracking receipts and interrupt criteria based on the target and the actual robot state. |
| `ik_continuity.py` | Check the continuity of IK joint targets; record the callbacks injected into runtime. |
| `window_review.py` | The output schema of window screening; the repair plan schema belongs to intervention. |

`detected=True/False` is the conclusion for this detection category, and `None` indicates no conclusion.
`status=ok/unknown/error` indicates normal return, cannot be determined, and call exception, respectively.
`risk` is a risk score ranging from 0 to 10, and `confidence` is optional, a confidence value ranging from 0 to 1; the two are not interchangeable.
Use `failure_risk` to determine which windows require re-review. After failure is confirmed, retrieve the root cause analysis from `diagnosis`.

`monitor_result()` defaults to converting detection hits to recover and unknown/exception cases to interrupt.
Active mode is delegated to the recovery executor by the workflow; passive mode only records without modifying execution. Whether to check before or after execution, how often to screen, and how many consecutive alarms trigger an upgrade, are configuration items for the `methods` process.
Window supervision interface uses the `screen()` flag/risk/why format, where flag indicates a need for review.

Service connection and replica selection are in `runtime/services/chat_client.py`, with hints and evidence arranged as follows.
`context/assembly/screening.py` and `context/assembly/diagnosis.py`. The detector invokes the model via injected services.
Local models or remote API are selected by the service and accessed via `integrations/providers`.
`config/evaluation/detection.json` is used to store default settings and prompts; runtime can be accessed through
`ROBOUSE_RSI_DETECTION_CONFIG=/path/detection.yaml`, load configuration, and preserve SCREENER_HOST,
QWEN_PORTS and other explicit environment settings continue to override values in the file.

Oracle truth evaluation is located in `evaluation/runners/oracle.py` and cannot be used as online model evidence.

## How detection results drive the workflow

For example, consider risk scores of 8, 3, 9, and 8. With a threshold of 7 and two consecutive alerts required, `ConsecutiveRisk` in `orchestration/rules.py` resets on the second window and requests expert review on the fourth. The rule maintains the count.

`EpisodeWorkflow` calls detection routines before and after action execution; `WindowSupervisionWorkflow` performs screening, asynchronous result processing, and validation after window scheduling and post-remediation. The two workflows operate at different timing points, allowing reuse of detection capabilities, but their execution contexts must be matched. See [Methods Guide](../../methods/README.md) for replacement methods.
