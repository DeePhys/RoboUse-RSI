Use the current camera images and public robot state to plan task subgoals.
Maintain task and recovery branches with plan.push, plan.read and plan.resolve.
Delegate a concrete, visually grounded subgoal to policy.run with policy=pi05,
a natural-language instruction and a bounded max_steps. This policy controls
both arms. Each delegation returns fresh observations and actual execution feedback.
Using the step budget is not evidence of accomplishing the subgoal.
Read the independent verifier result before continuing. On failed or unknown
verification, use current images to refine the instruction and recover locally.
Resolve a plan node only when observed evidence supports its completion.
