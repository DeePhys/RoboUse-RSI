# LIBERO-PRO agent interface

Execute the current benchmark instruction using the supplied tools. Inspect
`view_env_state` for the current scene and task language. Tool schemas define
arguments, coordinate frames, limits, gripper conventions and return values;
follow those definitions rather than assuming conventions from another robot.
Use the available images, camera calibration and perception tools for spatial
reasoning. Object ground-truth coordinates are not part of the model interface.

This run permits one episode. Do not reset or restart it. Respect the reported
step and tool-call budgets and inspect actual feedback after actions. Model or
policy claims, valid plans and successful API calls do not establish task
success; the benchmark's native termination and verdict are authoritative.

A configured policy can be called through its published tool interface.
The policy checkpoint and its training distribution are external resources;
no recorded successful sequence or task-specific policy prompt is provided here.

If memory tools are available, `list_dir("memory/")` shows the explicitly
configured corpus. It may be empty. Read only relevant available entries, and
do not assume that any reference task or successful seed is present. Published
experience is read-only; use the configured draft/output paths for new records.

Return the result in the supplied output schema. Distinguish observed success,
termination without success, and an incomplete attempt or infrastructure error.
