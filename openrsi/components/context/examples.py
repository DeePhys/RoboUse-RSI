"""Render already loaded approved examples, including their presentation budget."""

import json
import re


def examples_payload(entries, *, family, task, bank, max_images=0, image_offset=0):
    """Render selected examples with numbered native image attachments; never read files.

    The caller supplies validated entries, normally from
    memory.supervision_examples.load_supervision_examples(). ``image_offset``
    is the number of attachments preceding this block in the final request.
    """
    if any(type(value) is not int or value < 0 for value in (max_images, image_offset)):
        raise ValueError("Example image budgets and offsets must be nonnegative integers")
    text = examples_text(entries, family=family, task=task, bank=bank, max_images=max_images)
    images = []

    def attach(match):
        path = match.group(1)
        if path not in images:
            images.append(path)
        number = image_offset + images.index(path) + 1
        return f"[Worked-example image: attachment {number}]"

    text = re.sub(r"\[\[IMAGE:([^\]]+)\]\]", attach, text)
    if max_images and len(images) > max_images:
        raise ValueError(
            f"Worked examples require {len(images)} core images, exceeding max_images={max_images}"
        )
    return {
        "prompt": text,
        "images": images,
        "example_ids": [entry.id for entry in entries],
        "examples": [
            {
                "id": entry.id,
                "source": entry.source,
                "family": entry.content.data["family"],
                "task": entry.scope.key,
                "kind": entry.content.data["kind"],
            }
            for entry in entries
        ],
    }


def examples_text(entries, *, family, task, bank, max_images=0, images_as="markers"):
    if not entries:
        return ""
    picks = [
        (
            e.source,
            e.content.data["notes"],
            e.scope.key,
            e.content.data["family"],
            e.content.data["kind"],
        )
        for e in entries
    ]
    lines = []

    def emit(text):
        lines.append(text)

    k = len(picks)
    emit(
        f"WORKED EXAMPLE{'S' if k > 1 else ''} ({k}). "
        "Each one is a past episode, "
        + (
            "from another scene with the objects in other places"
            if family in ("robotwin", "robodojo")
            else "from a different kitchen with the objects in other places"
        )
        + ", "
        "shown in time order with the pictures, the numbers and the decisions that were made. "
        "Copy the way of reasoning and the shape of the repair. Never copy a coordinate, a pixel "
        "or an offset from an example: read those off the live pictures and numbers only. "
        "Most windows of the examples were passed as ok; that is the normal case.\n"
    )
    bodies = [entry.content.data["body"] for entry in entries]
    if max_images > 0:
        # drop optional frames (caption line + marker line) until the block fits: episode-end and
        # start context first, then mid/before, then repair checkpoints; core stage pictures stay.
        for pat in (
            r"\[Context\] The last recorded[^\n]*\n\[\[IMAGE:[^\]]+\]\]\n",
            r"\[Context\] The first window[^\n]*\n\[\[IMAGE:[^\]]+\]\]\n",
            r"\[Context\][^\n]*\n\[\[IMAGE:[^\]]+\]\]\n",
            r"\[Repair checkpoint[^\n]*\n\[\[IMAGE:[^\]]+\]\]\n",
        ):
            for j in range(len(bodies) - 1, -1, -1):
                while sum(b.count("[[IMAGE:") for b in bodies) > max_images and re.search(
                    pat, bodies[j]
                ):
                    bodies[j] = re.sub(pat, "", bodies[j], count=1)
    for i, (d, n, t, fam, kind) in enumerate(picks, 1):
        body = bodies[i - 1]
        for key in ("DIAG_PASS", "NOTE_PASS", "NOTE_FAULT", "NOTE_AFTER"):
            val = str(n.get(key.lower(), "")).strip()
            if key.startswith("NOTE") and val:
                val = "Commentary: " + val
            body = body.replace("{" + key + "}", val)
        # the released bank stores picture paths relative to the bank root; make them absolute
        body = re.sub(
            r"\[\[IMAGE:(?!/)([^\]]+)\]\]", lambda m: f"[[IMAGE:{bank}/{m.group(1)}]]", body
        )
        if images_as == "paths":
            body = re.sub(r"\[\[IMAGE:([^\]]+)\]\]", r"(example picture, open it: \1)", body)
        same = "the same task" if t == task else f"a related task ({t})"
        same += ", a repair" if kind == "repair" else ", the policy was rightly left alone"
        emit(f"=== Worked example {i} of {k}: {same} ===")
        emit(body.rstrip())
        emit(f"=== End of worked example {i} ===\n")
    emit("Everything below this line is the LIVE episode you are judging.\n")
    return "\n".join(lines)


def repair_example_text(c, dst, xf, tel_a, tel_b, *, has_after):
    body = f"""Task instruction of the example episode: {c["instruction"]}

{xf.get("start", "")}
[Example, stage 1 of 3] An earlier window of that episode. Overview image (one row per camera, left to right in time):
[[IMAGE:{dst}/pass.png]]
{tel_a}
Verdict that was given: {json.dumps({k: c["va"].get(k) for k in ("verdict", "diagnosis", "plan")}, ensure_ascii=False)}
{{NOTE_PASS}}

{xf.get("before", "")}
[Example, stage 2 of 3] A later window of the same episode:
[[IMAGE:{dst}/fault.png]]
{tel_b}
Verdict and plan that were given: {json.dumps({k: c["vb"].get(k) for k in ("verdict", "diagnosis", "plan")}, ensure_ascii=False)}
Execution log of that plan:
{chr(10).join(c["log"])}
{xf.get("ckpt", "")}{{NOTE_FAULT}}

"""
    if has_after:
        body += f"""[Example, stage 3 of 3] The window right after the hand-back to the policy:
[[IMAGE:{dst}/after.png]]
{{NOTE_AFTER}}
"""
    else:
        body += "[Example, stage 3 of 3] No further window: the episode ended during the hand-back.\n{NOTE_AFTER}\n"
    body += xf.get("end", "")
    body = re.sub(r"\n{3,}", "\n\n", body)
    return body


def pass_example_text(c, dst, xf, mid, tel_a, tel_b):
    def vj(value):
        return json.dumps(
            {key: value.get(key) for key in ("verdict", "diagnosis", "plan")}, ensure_ascii=False
        )

    body = f"""Task instruction of the example episode: {c["instruction"]}
(In this episode the monitor never intervened. A fast local check flagged these windows as unusual; the monitor looked and passed them.)

{xf.get("start", "")}
[Example, stage 1 of 3] A flagged window. Overview image (one row per camera, left to right in time):
[[IMAGE:{dst}/pass.png]]
{tel_a}
Verdict that was given: {vj(c["va"])}
{{NOTE_PASS}}

{mid}[Example, stage 2 of 3] A later flagged window of the same episode:
[[IMAGE:{dst}/pass2.png]]
{tel_b}
Verdict that was given: {vj(c["vb"])}
{{NOTE_FAULT}}

"""
    if c["imgs"][2]:
        body += f"[Example, stage 3 of 3] The last window of the episode, the policy still on its own:\n[[IMAGE:{dst}/end.png]]\n{{NOTE_AFTER}}\n"
    else:
        body += "[Example, stage 3 of 3] No later window was recorded.\n{NOTE_AFTER}\n"
    return body
