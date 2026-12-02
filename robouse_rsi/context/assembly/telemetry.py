from robouse_rsi.config.context import TelemetryPresentation


def telemetry_lines(telemetry: dict, report: dict, *, presentation=None, findings=()) -> list:
    """Render travel in cm, joint error in radians and gripper opening in [0, 1].

    Tracking error compares joint targets with measured joints; it is not a
    force or finger-gap measurement. Emit the active arm last because the
    recovery driver uses the last end-effector position as its staging point.
    """
    chunks = telemetry.get("chunks", []) or []
    # RoboTwin windows describe displacement; absolute poses are listed once below.
    is_robotwin = str(telemetry.get("schema") or "") == "robotwin" or any(
        "cmd_end" in chunk for chunk in chunks
    )
    presentation = presentation or TelemetryPresentation.defaults(
        "robotwin" if is_robotwin else "robodojo"
    )
    chunk_limit = presentation.chunks
    shown = chunks[-chunk_limit:] if chunk_limit > 0 else chunks
    active = str(telemetry.get("active_arm") or "right")
    other = "left" if active == "right" else "right"

    lines = _chunk_table(chunks, shown, is_robotwin)
    lines.extend("  " + finding.reason for finding in findings)

    lines.append("")
    lines.extend(_empty_closure_lines(telemetry))
    lines.extend(_arm_pose_lines(telemetry, chunks, active, other))
    if is_robotwin:
        lines.extend(_joint_state_lines(telemetry, chunks))
    committed_steps = report.get("committed_timestep")
    max_steps = report.get("max_steps")
    horizon = telemetry.get("horizon")
    if committed_steps is not None and max_steps:
        lines.append(
            f"Policy steps used so far: {int(committed_steps)} of {int(max_steps)} "
            f"({max(0, int(max_steps) - int(committed_steps))} left"
            + (f"; one chunk is {int(horizon)} steps" if horizon else "")
            + "). "
            "Budget accounting follows the executor configuration."
        )
    return lines


def _chunk_table(chunks, shown, is_robotwin):
    lines = [
        f"What the arms did in the last {len(shown)} chunk(s)"
        + (
            f" (of {len(chunks)} so far this episode; earlier chunks not shown)"
            if len(chunks) > len(shown)
            else ""
        )
        + ". Travel is in cm, opening is 0 (shut) to 1 (open):",
        "chunk  steps        left cm  right cm   left open  right open   joint err L/R (rad)",
    ]
    if is_robotwin:
        lines[-1] = (
            "chunk steps     left hand moved (dx,dy,dz cm)  right hand moved (dx,dy,dz cm)  "
            "open L / R    policy grip cmd L / R    joint err L / R (rad)"
        )
        lines.insert(
            -1,
            "Each line is what CHANGED in that chunk. Grip cmd is what the policy told the fingers "
            "(0 close .. 1 open, a-b = range within the chunk); '=' means same as the chunk before.",
        )
        prev_cmd = None
        for c in shown:
            g = c.get("grip") or [None, None]
            cg = c.get("cmd_grip_range")
            cmd = (
                ["{}-{}".format(*r) if r[0] != r[1] else f"{r[0]}" for r in cg]
                if cg
                else ["?", "?"]
            )
            cmd_s = " / ".join(
                "=" if prev_cmd and prev_cmd[k] == cmd[k] else cmd[k] for k in range(2)
            )
            prev_cmd = cmd
            err = c.get("track_err_arm_rad")
            lines.append(
                "{:<5} {:<9} {:<30} {:<31} {:<13} {:<24} {}".format(
                    c.get("chunk"),
                    f"{c['t'][0]}-{c['t'][1]}",
                    _displacement(c, "left"),
                    _displacement(c, "right"),
                    f"{g[0]} / {g[1]}",
                    cmd_s,
                    ("{} / {}".format(*err) if err else c.get("track_err_rad")),
                )
            )
    else:
        for c in shown:
            moved = c.get("moved_cm") or [None, None]
            grip = c.get("grip") or [None, None]
            lines.append(
                "{:<6} {:<12} {:<8} {:<10} {:<10} {:<12} {}".format(
                    c.get("chunk"),
                    f"{c['t'][0]}-{c['t'][1]}",
                    str(moved[0]),
                    str(moved[1]),
                    str(grip[0]),
                    str(grip[1]),
                    (
                        "{} / {}".format(*c["track_err_arm_rad"])
                        if c.get("track_err_arm_rad")
                        else c.get("track_err_rad")
                    ),
                )
            )

    return lines


def _empty_closure_lines(tel):
    lines = []
    empties = tel.get("empty_closures") or []
    if empties:
        lines.append(
            f"Gripper closed all the way with nothing between the fingers "
            f"({len(empties)} time(s) this episode, newest {min(len(empties), 4)} shown). "
            "An opening cannot tell 'holding something' from 'open', so the absence of an"
        )
        lines.append("entry is not evidence that anything is held.")
        for e in empties[-4:]:
            lines.append(
                f"  step {e.get('t')}: {e.get('arm')} hand, end-effector was at "
                f"{e.get('eef')}, opening {e.get('opening')}"
            )
    else:
        lines.append("So far this episode neither gripper has closed all the way on nothing.")

    return lines


def _arm_pose_lines(tel, allc, active, other):
    lines = []
    # Name the working hand outright. Which arm the policy uses varies by task
    # AND by layout, so the judge cannot assume and must not have to infer it
    # from the table every window.
    total = {"left": 0.0, "right": 0.0}
    for c in allc:
        m = c.get("moved_cm") or []
        if len(m) == 2:
            total["left"] += float(m[0] or 0.0)
            total["right"] += float(m[1] or 0.0)
    if min(total.values()) > 15.0:
        # Bimanual episode: both arms have done real work. Calling one of them "the one doing
        # this task" made the judge ignore the other (rtj12 lift_pot / pick_dual_bottles).
        lines.append(
            f"BOTH hands are working in this task (left travelled {total['left']:.1f} cm, "
            f"right {total['right']:.1f} cm). Check each hand separately against the task, "
            f'and write "arm" in every step; a step without it goes to the {active} hand.'
        )
    elif max(total.values()) > 0:
        lines.append(
            f"The {active} hand is the one doing this task "
            f"(travelled {total[active]:.1f} cm so far against "
            f"{total[other]:.1f} cm for the {other}). Your steps drive it "
            f'unless you write "arm": "{other}" explicitly.'
        )
    else:
        lines.append(
            f"Neither hand has moved yet; steps go to the {active} hand "
            f'unless you write "arm": "{other}".'
        )
    lines.append("")

    poses = tel.get("eef_now") or {}
    for side in (other, active):
        pose = poses.get(side)
        if not pose:
            continue
        tag = "(the arm your steps drive by default)" if side == active else "(the other arm)"
        lines.append(
            f"{side} hand {tag}: End-effector is now at {[round(float(v), 4) for v in pose[:3]]}, "
            f"opening {(tel.get('opening_now') or {}).get(side)}, "
            f"wrist quaternion (w,x,y,z) {[round(float(v), 3) for v in pose[3:]]}."
        )

    return lines


def _joint_state_lines(telemetry, chunks):
    lines = []
    measured = telemetry.get("measured_joints_now") or {}
    command = (chunks[-1].get("cmd_end") if chunks else None) or telemetry.get("joints_now")

    def rounded_joints(values):
        return [round(float(value), 3) for value in values] if values else None

    lines.append("Joint state now (rad; 6 arm joints per arm, shoulder to wrist):")
    lines.append(
        f"  measured   left {rounded_joints(measured.get('left'))}   "
        f"right {rounded_joints(measured.get('right'))}"
    )
    if command and len(command) >= 14:
        lines.append(
            f"  the policy's last command: left {rounded_joints(command[0:6])} grip {round(float(command[6]), 2)}   "
            f"right {rounded_joints(command[7:13])} grip {round(float(command[13]), 2)}"
        )
    lines.append(
        "  A large gap between measured and commanded joints is a tracking discrepancy; its cause needs additional evidence."
    )
    return lines


def _displacement(chunk, side):
    a = chunk.get(f"{side}_ee_start")
    b = chunk.get(f"{side}_ee_pose")
    if a and b:
        return "({:+.1f},{:+.1f},{:+.1f})".format(
            *[(float(b[i]) - float(a[i])) * 100 for i in range(3)]
        )
    return "(?)"
