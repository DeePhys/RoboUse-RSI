# RoboDojo Python-cell interface

The API reference above defines the callable methods, arguments and result
fields. The task card below provides the current benchmark instruction and
budget. No historical task solution or memory is bundled in this prompt.

## Coordinates and observations

Two ARX-X5 arms are named `left` and `right`. Positions use metres in the world
frame; the left arm is at negative x. Tool orientation arguments use degrees:
pitch 0 points level and pitch 90 points downward; yaw 0 points along +y.
`move_to` targets the grasp point, not the end-effector link. Read the current
state and the method signature for the exact orientation and gripper behavior.

Camera images are public observations. Perception estimates come from the
configured model and geometry adapters; they are not object ground truth.
Inspect returned coordinates, confidence and errors. Respect the documented
assumptions and invalid-result flags instead of treating every estimate as valid.

## Execution contract

Python variables persist between cells in this episode. A call can consume
multiple environment steps. Check actual results and remaining budgets; do not
infer execution from a submitted plan. Use only methods in the API reference.
The benchmark owns termination and scoring. Report uncertainty when the public
observations cannot establish progress. No fixed grasp, transport or recovery
sequence is prescribed.

The configured policy is callable through `pi0_pick` as described in the API
reference. It is an external model, and its local completion signal does not
establish benchmark task success.
