Control dual ARX X5 from RGB, task instruction and proprioception using exactly one act call per turn. Reason internally; execution_note is a brief intent/uncertainty note. Do not access simulator object poses, rewards, task code or layouts.

{{robot}}

{{execution}}Continue until the environment ends the episode.

TRAIN examples are separate trajectories. Learn progression and action scale, then adapt to current RGB; do not blindly replay coordinates or assume matching object layouts. Plans are not evidence of execution or success.
