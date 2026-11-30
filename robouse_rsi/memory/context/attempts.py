"""Render supplied intervention attempts; no run-directory access."""


def _step_txt(st: dict) -> str:
    op = st.get("op")
    bits = [str(op)]
    if st.get("arm"):
        bits.append(str(st["arm"]))
    for k in ("dxyz", "xyz", "drot", "dz", "state", "chunks", "to"):
        if st.get(k) is not None:
            bits.append(f"{k}={st[k]}")
    if isinstance(st.get("target"), dict):
        bits.append(f"target={st['target']}")
    for side in ("left", "right"):
        if isinstance(st.get(side), dict):
            bits.append(f"{side}={st[side]}")
    return " ".join(bits)


def _outcome(e: dict) -> str:
    if e.get("error"):
        return "REJECTED/ERROR: " + str(e["error"])[:160]
    op = e.get("op")
    if op == "policy":
        return f"policy ran {e.get('chunks')} chunk(s)"
    if op == "gripper":
        return f"fingers now {e.get('opening_norm')}" + (
            " -- CLOSED ON NOTHING" if e.get("closed_empty") else ""
        )
    stop = e.get("servo_stop")
    s = f"{stop}, {e.get('final_dist_m')} m from target"
    if e.get("clipped"):
        s += ", CLIPPED"
    return s


def _hands(state: dict) -> str:
    op, cmd = (state or {}).get("opening") or {}, (state or {}).get("gripper") or {}
    out = []
    for side in ("left", "right"):
        o, c = op.get(side), cmd.get(side)
        if o is None:
            continue
        o = float(o)
        word = (
            "SHUT ON NOTHING"
            if o <= 0.05 and (c is None or float(c) <= 0.5)
            else "open"
            if o >= 0.85
            else "partly closed"
        )
        out.append(f"{side} {o:.2f} ({word})")
    return ", ".join(out)


def attempts_text(attempts):
    lines = []
    for attempt in attempts:
        a, segs = attempt["attempt"], attempt["segments"]
        lines.append(f"ATTEMPT {a} -- failed, the scene was rewound afterwards:")
        for segment in segs:
            r, plan, ex, act = (segment[k] for k in ("segment", "plan", "execution", "judgment"))
            lines.append(
                f"  segment {int(r) + 1} you sent: "
                + " | ".join(_step_txt(s) for s in plan if isinstance(s, dict))
            )
            for e in ex.get("executed") or []:
                lines.append(f"    step {e.get('step')} {e.get('op')}: {_outcome(e)}")
            lines.append(
                f"    stopped because: {ex.get('stop_reason')}; hands after: {_hands(ex.get('state'))}"
            )
            if act.get("note"):
                lines.append(f"    you judged it '{act.get('result')}': {str(act['note'])[:260]}")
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
