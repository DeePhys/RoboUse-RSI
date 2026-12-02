# Adapted from RoboICL (MIT); see licenses/RoboICL-MIT.txt.
"""Bind method documents to the executor contract and selected memory format."""

from robouse_rsi.config.prompt_sources import prompt_files, render_prompt
from robouse_rsi.execution.policies.instructions import action_tensor_instructions

DEFAULT_FILES = {
    name: f"robouse_rsi/methods/robo_icl/prompts/{name}.md" for name in ("controller", "memory")
}


def control_prompt(c, sources=None):
    files = prompt_files(sources, defaults=DEFAULT_FILES)
    contract = action_tensor_instructions(c)
    sections = [render_prompt(files["controller"], contract)]
    if c.train_result_observations or c.live_anchor_count:
        chunks = (
            "TRAIN and retained LIVE chunks"
            if c.train_result_observations and c.live_anchor_count
            else "TRAIN chunks"
            if c.train_result_observations
            else "Retained LIVE chunks"
        )
        sections.append(render_prompt(files["memory"], {"chunks": chunks}))
    if contract["guard"]:
        sections.append(contract["guard"])
    return "\n\n".join(sections)
