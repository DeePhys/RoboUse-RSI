def _step_txt(step: dict) -> str:
    op = step.get("op")
    bits = [str(op)]
    if step.get("arm"):
        bits.append(str(step["arm"]))
    for key in ("dxyz", "xyz", "drot", "dz", "state", "chunks", "to"):
        if step.get(key) is not None:
            bits.append(f"{key}={step[key]}")
    if isinstance(step.get("target"), dict):
        bits.append(f"target={step['target']}")
    for side in ("left", "right"):
        if isinstance(step.get(side), dict):
            bits.append(f"{side}={step[side]}")
    return " ".join(bits)


def _outcome(execution: dict) -> str:
    if execution.get("error"):
        return "REJECTED/ERROR: " + str(execution["error"])[:160]
    op = execution.get("op")
    if op == "policy":
        return f"policy ran {execution.get('chunks')} chunk(s)"
    if op == "gripper":
        return f"fingers now {execution.get('opening_norm')}" + (
            " -- CLOSED ON NOTHING" if execution.get("closed_empty") else ""
        )
    stop = execution.get("servo_stop")
    summary = f"{stop}, {execution.get('final_dist_m')} m from target"
    if execution.get("clipped"):
        summary += ", CLIPPED"
    return summary


def _hands(state: dict) -> str:
    openings = (state or {}).get("opening") or {}
    commands = (state or {}).get("gripper") or {}
    out = []
    for side in ("left", "right"):
        opening = openings.get(side)
        command = commands.get(side)
        if opening is None:
            continue
        opening = float(opening)
        if opening <= 0.05 and (command is None or float(command) <= 0.5):
            word = "SHUT ON NOTHING"
        elif opening >= 0.85:
            word = "open"
        else:
            word = "partly closed"
        out.append(f"{side} {opening:.2f} ({word})")
    return ", ".join(out)


def attempts_text(attempts):
    lines = []
    for attempt in attempts:
        attempt_number = attempt["attempt"]
        lines.append(f"ATTEMPT {attempt_number} -- failed, the scene was rewound afterwards:")
        for segment in attempt["segments"]:
            segment_index = segment["segment"]
            plan = segment["plan"]
            execution = segment["execution"]
            judgment = segment["judgment"]
            lines.append(
                f"  segment {int(segment_index) + 1} you sent: "
                + " | ".join(_step_txt(step) for step in plan if isinstance(step, dict))
            )
            for step in execution.get("executed") or []:
                lines.append(f"    step {step.get('step')} {step.get('op')}: {_outcome(step)}")
            lines.append(
                f"    stopped because: {execution.get('stop_reason')}; "
                f"hands after: {_hands(execution.get('state'))}"
            )
            if judgment.get("note"):
                lines.append(
                    f"    you judged it '{judgment.get('result')}': {str(judgment['note'])[:260]}"
                )
    if not lines:
        return ""
    return (
        "WHAT YOU ALREADY TRIED IN THIS INTERVENTION (all of it failed and was undone):\n"
        + "\n".join(lines)
        + "\n\nLearn from this before you plan. Name, in your diagnosis, what made the last attempt fail "
        "and what you change because of it. Your next plan must differ from every plan above in at "
        "least one real way: a different position (by 5 mm or more), a different approach direction "
        "or height, the other arm, a different gripper state, or grasping yourself instead of handing "
        "back. Repeated-plan rejection depends on the configured intervention strategy."
    )
