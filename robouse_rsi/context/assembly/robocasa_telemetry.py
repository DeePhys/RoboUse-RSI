"""Supervision context from measured RoboCasa action history."""

from robouse_rsi.config.context import TelemetryPresentation


def telemetry_lines(tel: dict, r: dict, *, presentation=None, findings=()) -> list[str]:
    # Only the last few chunks, and only columns that map to visible changes. A whole-episode table reaches
    # 30 rows x 12 numbers by window 15, slowing inference and soaking up attention on numbers; what matters is
    # what changed in the image. The per-row absolute eef_to is of no use to the model (the current position is
    # given once at the end), and the base column is always the same for arm-only policies, so it is printed only when the base actually moved.
    # 2026-09-20 (user): the judge was missing proprioception, the actions taken, and history
    # beyond 3 chunks. Now: the last TEL_CHUNKS (default 20) chunks as a table that also gives
    # where the hand ended and the wrist orientation; every earlier chunk of the episode is
    # sampled into a trajectory summary below, re-sent every window, so it survives compaction.
    presentation = presentation or TelemetryPresentation.defaults("robocasa")
    nkeep = presentation.chunks
    allc = tel.get("chunks", [])
    shown = allc[-nkeep:] if nkeep > 0 else allc
    earlier = allc[: len(allc) - len(shown)]
    lines = [
        f"What the arm did in the last {len(shown)} chunk(s)"
        + (
            f" (of {len(allc)} so far this episode; the earlier ones are summarised below)"
            if earlier
            else ""
        )
        + ". Commands are in cm and radians; hand = end-effector position at the end of"
        " the chunk (world m); wrist = roll/pitch/yaw in degrees:",
        "chunk  steps     commanded dxyz(cm)     commanded drot(rad)  grip cmd  travelled(cm) width(mm)  hand xyz (m)              wrist rpy (deg)",
    ]
    for c in shown:
        lines.append(
            "{:<6} {:<9} {:<22} {:<20} {:<9} {:<13} {:<10} {:<25} {}".format(
                c["chunk"],
                f"{c['t'][0]}-{c['t'][1]}",
                str(c["cmd_dpos_cm"]),
                str(c["cmd_drot_rad"]),
                c["cmd_gripper"],
                c["moved_cm"],
                c["width_mm"],
                str(c.get("eef_to", "?")),
                str(c.get("eef_rpy_deg", "?")),
            )
        )
    if earlier:
        k = max(1, -(-len(earlier) // 12))  # at most ~12 sampled rows
        samp = earlier[::k]
        if samp[-1] is not earlier[-1]:
            samp.append(earlier[-1])
        lines.append("")
        lines.append(
            f"Earlier in this episode (every {k} chunk(s) of the first {len(earlier)}): "
            "step, hand xyz (m), wrist rpy (deg), gripper width (mm), grip cmd"
        )
        for c in samp:
            lines.append(
                "  step {:<5} hand {:<25} wrist {:<22} width {:<6} grip cmd {}".format(
                    c["t"][1],
                    str(c.get("eef_to", "?")),
                    str(c.get("eef_rpy_deg", "?")),
                    c.get("width_mm"),
                    c.get("cmd_gripper"),
                )
            )
        base = c.get("cmd_base")
        if base is not None and (c.get("base_mode_frac") or 0) > 0:
            lines.append(f"       base command {base} frac {c.get('base_mode_frac')}")
    for finding in findings:
        lines.append("  " + finding.reason)
    ga = tel.get("grasp_attempts") or []
    lines.append("")
    if ga:
        if presentation.pick_place_hold_hint:
            # cosmos pick-and-place (judge_driver_v7.sh exports TEL_PNP_HOLD=1): after a close,
            # a width that stopped at 12-50 mm with no new empty entry is usually a held object,
            # so the judge is told how to read it instead of that the width cannot show a hold.
            lines.append(
                f"Gripper open/close events this episode ({len(ga)} total, newest {min(len(ga), 4)} shown). Aperture alone"
            )
            lines.append(
                "identifies 'shut all the way with nothing between the fingers'; a missing entry does not by itself prove"
            )
            lines.append(
                "a hold, and while grip cmd is near -1 (open) the width cannot tell holding from open. After a close (grip"
            )
            lines.append(
                "cmd near +1), fingers that stopped between about 12 and 50 mm and stayed there, with no new entry for that"
            )
            lines.append(
                "close, are usually on the object: supporting evidence, not proof. A miss or a drop is the object seen"
            )
            lines.append(
                "still at its source while the hand is elsewhere, or at rest away from the hand, in a third-person row."
            )
        else:
            lines.append(
                f"Gripper open/close events this episode ({len(ga)} total, newest {min(len(ga), 4)} shown). The only state that can be"
            )
            lines.append(
                "identified from aperture alone is 'shut all the way with nothing between the"
            )
            lines.append(
                "fingers'; aperture cannot tell 'holding something' from 'open', so the absence"
            )
            lines.append("of an entry is not evidence that anything is held.")
        for e in ga[-4:]:
            # The server writes English "closed-empty" / "reopened" (_grasp_events in
            # env_service.py), but this once checked for the Chinese word for "closed", so every empty
            # closure was rendered as "opened again" -- while the brief told the judge to look for the
            # string "closed all the way", which never appeared in the table. Accept both; do not rely on language alignment.
            ev = (
                "closed all the way, nothing between the fingers"
                if str(e.get("event", "")).startswith(("closed", "闭合"))
                else "opened again"
            )
            lines.append(
                f"  step {e['t']}: {ev}; end-effector was at {e['eef']}, aperture {e.get('width_mm')} mm"
            )
        lines.append(
            "  A move-to whose target is within 8 cm of one of these points, or of any point in"
        )
        lines.append(
            "  visited_points, may travel up to 60 cm in that one call (retracing the arm's path)."
        )
    else:
        lines.append("So far this episode the gripper has never closed all the way on nothing.")
    pg = tel.get("pre_grasp_pose") or (r.get("pre_grasp_pose") if isinstance(r, dict) else None)
    if pg:
        lines.append(
            f"Pre-grasp anchor: at step {pg.get('t')}, just before the empty closure at step {pg.get('miss_t')}, "
            f"the end-effector was at {pg.get('eef')} with the fingers open ({pg.get('width_mm')} mm). "
            'The plan step {"op": "retreat", "to": "pre_grasp"} returns the hand there along its own path and '
            "opens the fingers; a policy hand-back from there lets the policy redo its own approach and grasp. "
            "Look at the object first: the miss may have moved it."
        )
    if tel.get("eef_rpy_now_deg") is not None:
        lines.append(
            f"Wrist orientation now: roll/pitch/yaw {tel.get('eef_rpy_now_deg')} deg "
            f"(quaternion x,y,z,w {tel.get('eef_quat_now')})."
        )
    if tel.get("joint_pos_now"):
        lines.append(f"Arm joint positions now (rad): {tel.get('joint_pos_now')}.")
    # keep this line LAST among the pose lines and its wording unchanged: judge_driver_v7.sh
    # greps the last "End-effector is now at [...]" for the re-stage point.
    lines.append(f"End-effector is now at {tel.get('eef_now')}, aperture {tel.get('width_mm')} mm.")
    # Step clock. Chunks handed back to the policy (16 steps per chunk) and every step of the model's own
    # move_to / nudge etc. are deducted from it (env_service._raw_step). Without the number, the model treated
    # hand-backs as free probes and four cells ended at the step limit.
    _ct, _mx = r.get("committed_timestep"), r.get("max_steps")
    if _ct is not None and _mx:
        lines.append(
            f"Policy steps used so far: {int(_ct)} of {int(_mx)} ({max(0, int(_mx) - int(_ct))} left; "
            f"policy chunks and your own moves both count). Every step of the episode comes out of these, "
            f"your own moves included."
        )
    return lines
