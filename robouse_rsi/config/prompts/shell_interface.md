# RoboDojo shell command contract

Use `robo --help` to list commands. Each call returns JSON. Current RGB frames
and robot state are in `obs/`; use only these public observations. A task's
instruction comes from the benchmark. No task solution or historical memory is
provided by this interface.

Arms are `left` and `right`. Positions and relative translations use metres in
the world frame. Rotation arguments use degrees. `obs/state.json` reports the
current state. Inspect returned errors, clipping, step counts and termination.

| Command | Arguments and effect |
| --- | --- |
| `robo obs` | Refresh observations; no control steps |
| `robo status` | Last result, current step, command budget and termination |
| `robo move ARM --dx X --dy Y --dz Z` | Relative world translation; unspecified axes are zero, each axis clipped to ±0.2 m |
| `robo rotate ARM --roll R --pitch P --yaw Y --frame world` | Relative rotation, each angle clipped to ±90 degrees; frame can be `world` or `tool` |
| `robo point ARM PRESET --open AXIS` | Orientation preset `down`, `forward` or `down45`; opening axis `x`, `y` or `z` |
| `robo gripper ARM VALUE` | `open`, `close` or numeric opening in [0, 1] |
| `robo home ARM` | Return `left`, `right` or `both` arms to initial joints |
| `robo wait SECONDS` | Hold position; nonnegative duration capped at 5 seconds |
| `robo done` | End this episode; does not declare benchmark success |

`obs`, `status` and `done` do not consume the 60-command motion budget. Control
runs at 25 Hz and also consumes the benchmark's step budget. A command may
partially execute before termination or failure; read its receipt before
continuing. The benchmark supplies the final score. Do not reset the episode.
