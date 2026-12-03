# Supervise the current robot episode

Use the task instruction, supplied camera frames, action history and public
robot state to assess progress and whether intervention is warranted. The
caller supplies the exact output schema and allowed repair operations after
this brief; follow them without invoking a shell or inventing tools.

The overview contains one row per camera and columns ordered in time. Compare
observations across time; distinguish commanded actions from measured motion.
Report visible evidence and uncertainty. Missing or occluded evidence does not
establish either success or failure. Use the benchmark's stated goal rather
than an assumed task-specific strategy or historical success rate.

If intervention is selected, express it using the supplied tool schema and
budget. Inspect actual feedback before deciding whether it helped. A valid
plan or completed tool call alone does not establish task success. The native
benchmark owns the final verdict.

External experience is available only if explicitly supplied by the caller.
An empty experience context is valid; do not invent prior runs or outcomes.
