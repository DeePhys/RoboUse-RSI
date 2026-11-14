# 3. The `robot` API

Cameras are named head, left_wrist and right_wrist. Arms are left and right.

{{robot_api}}

Errors are Python exceptions with a message saying what to change: `ValueError` (bad or impossible
arguments; nothing happened), `NotExecuted` (a goto that cannot be done; nothing moved), `Blocked` and
`Dropped` (a goto that ran and was stopped, or an open still on what it held; the message is the Move
or the Grip), `NotFound`, `RobotError`
(`NotExecuted`, `Blocked` and `Dropped` are ones); the names are defined in the session. Catch them
in code when you have a plan B, or check a doubtful pose first with `dry_run=True`, which reports
instead of raising.
