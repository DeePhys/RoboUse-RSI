"""Select native review evidence from canonical interactions, without I/O.

First/recent image retention and the 1500/1200 character older-turn limits
follow Spotter's Qwen transcript compaction (see THIRD_PARTY_NOTICES.md#spotter).
Native evidence uses MemoryUnit-backed interactions, not a second transcript.
"""

import json
from copy import deepcopy


def review_history(records, *, telemetry_chunks, keep_recent_turns):
    executed = [i for i in records if i.provenance != "judge"]
    selected = executed[-telemetry_chunks:] if telemetry_chunks else executed
    telemetry = [
        {
            "start": i.observation.step,
            "end": i.result_observation.step,
            "source": i.provenance,
            "executed": i.receipt.executed,
            "feedback": i.proposed_action.execution_note,
        }
        for i in selected
    ]
    reviews = []
    if keep_recent_turns:
        turns = [i for i in records if i.provenance == "judge"]
        for index, interaction in enumerate(turns):
            evidence = deepcopy(dict(interaction.monitor_events[0].evidence))
            full = index == 0 or index >= len(turns) - keep_recent_turns
            reviews.append(
                {
                    "step": interaction.observation.step,
                    "evidence": evidence["snapshot"]
                    if full
                    else json.dumps(evidence["snapshot"], ensure_ascii=False)[:1500],
                    "decision": evidence["decision"]
                    if full
                    else json.dumps(evidence["decision"], ensure_ascii=False)[:1200],
                    "images": list(interaction.observation.images.values()) if full else [],
                    "abbreviated": not full,
                }
            )
    return telemetry, reviews
