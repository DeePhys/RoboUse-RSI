import base64
import io
import json
import os
import re
import time
import urllib.error
import urllib.request
from pathlib import Path

from robouse_rsi.integrations.providers.message_retention import compress_messages

HOST = os.environ.get("QWEN_HOST", os.environ.get("SCREENER_HOST", "127.0.0.1"))
PORTS = [int(p) for p in os.environ.get("QWEN_PORTS", "8301,8302,8303,8304").split(",")]
KEEP_RECENT_TURNS = int(
    os.environ.get("QWEN_KEEP_TURNS", "3")
)  # number of recent turns kept in full (with images)


def _image_part(path: str) -> dict:
    image_bytes = Path(path).read_bytes()
    mime = "image/png" if image_bytes[:8] == b"\x89PNG\r\n\x1a\n" else "image/jpeg"
    encoded = base64.b64encode(image_bytes).decode()
    return {"type": "image_url", "image_url": {"url": f"data:{mime};base64,{encoded}"}}


POINT_TILES = os.environ.get("QWEN_POINT_TILES", "0") == "1"  # the driver turns it on for RoboCasa
CAMS = ("primary", "secondary", "wrist")


def _png_part(image) -> dict:
    buffer = io.BytesIO()
    image.save(buffer, "PNG")
    return {
        "type": "image_url",
        "image_url": {
            "url": "data:image/png;base64," + base64.b64encode(buffer.getvalue()).decode()
        },
    }


def _image_parts_split(path: str) -> list:
    """Provide individual camera images for Qwen's image-local point coordinates.

    Split a checkpoint strip into three cameras. Keep a montage intact and append
    each camera's newest frame so point targets have an unambiguous image.
    """
    if not POINT_TILES:
        return [_image_part(path)]
    try:
        from PIL import Image

        image = Image.open(path).convert("RGB")
    except Exception:
        return [_image_part(path)]
    width, height = image.size
    if width == 3 * height:  # checkpoint: primary | secondary | wrist
        tile_size = height
        parts = []
        for i, cam in enumerate(CAMS):
            parts.append({"type": "text", "text": f"{cam} camera, now:"})
            parts.append(_png_part(image.crop((i * tile_size, 0, (i + 1) * tile_size, tile_size))))
        return parts
    if width % 4 == 0 and height % (3 * (width // 4)) == 0:  # montage: 3 rows x 4 columns
        tile_size = width // 4
        top = height - 3 * tile_size
        parts = [_image_part(path)]
        for i, cam in enumerate(CAMS):
            parts.append(
                {
                    "type": "text",
                    "text": f"{cam} camera, newest frame (point targets in this picture):",
                }
            )
            bounds = (
                3 * tile_size,
                top + i * tile_size,
                4 * tile_size,
                top + (i + 1) * tile_size,
            )
            parts.append(_png_part(image.crop(bounds)))
        return parts
    return [_image_part(path)]


def _trim(messages: list) -> list:
    return compress_messages(messages, keep_recent_turns=KEEP_RECENT_TURNS)


def run_from_options(options):
    prompt = Path(options.prompt).read_text(encoding="utf-8", errors="replace")
    # Interleave example pictures with their corresponding text.
    content = []
    for i, part in enumerate(re.split(r"\[\[IMAGE:([^\]]+)\]\]", prompt)):
        if i % 2 == 0:
            if part.strip():
                content.append({"type": "text", "text": part})
        elif os.path.exists(part):
            content.append(_image_part(part))
        else:
            content.append({"type": "text", "text": "(example picture unavailable)"})
    if not content:
        content = [{"type": "text", "text": prompt}]
    if options.image and os.path.exists(options.image):
        content.extend(_image_parts_split(options.image))

    if options.resume and os.path.exists(options.resume):
        transcript_path = options.resume
        try:
            messages = json.loads(Path(transcript_path).read_text())
        except Exception:
            messages = []
    else:
        transcript_path = os.path.join(
            os.path.dirname(os.path.abspath(options.out)),
            f"qwen_session_{int(time.time() * 1000)}.json",
        )
        messages = []
    messages.append({"role": "user", "content": content})
    # --think 1: the first request stops at the thinking budget (QWEN_THINK_BUDGET); if the thinking has
    # not closed by then, a closing line and </think> are appended as the assistant's own text and the
    # model continues with the answer (vLLM continue_final_message), which gets its own 3000 tokens.
    thinking = options.think == "1"
    think_budget = int(os.environ.get("QWEN_THINK_BUDGET") or 5000)
    answer_tokens = 3000
    payload = {
        "model": options.model,
        "messages": _trim(messages),
        "max_tokens": think_budget if thinking else answer_tokens,
        "temperature": 0.2,
        "chat_template_kwargs": {"enable_thinking": thinking},
    }
    BUDGET_CLOSE = (
        "\n\nConsidering the limited time by the user, I have to give the answer based on the "
        "thinking directly now.\n</think>\n\n"
    )

    rec = {"result": "", "session_id": transcript_path, "duration_ms": 0}
    t0 = time.time()
    last = None
    # Pick a replica by hashing the transcript file name; fall through to the next one if it is unreachable.
    start = sum(map(ord, os.path.basename(transcript_path))) % len(PORTS)
    for attempt in range(options.retries + 1):
        port = PORTS[(start + attempt) % len(PORTS)]
        try:
            req = urllib.request.Request(
                f"http://{HOST}:{port}/v1/chat/completions",
                data=json.dumps(payload).encode(),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=options.timeout) as resp:
                data = json.loads(resp.read().decode())
            ch = (data.get("choices") or [{}])[0].get("message") or {}
            text = ch.get("content") or ""
            finish = (data.get("choices") or [{}])[0].get("finish_reason")
            cut_think = "</think>" not in text
            if thinking and (finish == "length" or (cut_think and "<think>" in text)):
                # out of budget inside the thinking: close it and continue with the answer;
                # out of tokens after the thinking closed (the answer itself was cut): continue the answer
                partial = text + BUDGET_CLOSE if cut_think else text
                cont = dict(
                    payload,
                    messages=list(payload["messages"])
                    + [{"role": "assistant", "content": partial}],
                    max_tokens=answer_tokens,
                    add_generation_prompt=False,
                    continue_final_message=True,
                )
                req2 = urllib.request.Request(
                    f"http://{HOST}:{port}/v1/chat/completions",
                    data=json.dumps(cont).encode(),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with urllib.request.urlopen(req2, timeout=options.timeout) as resp2:
                    data2 = json.loads(resp2.read().decode())
                text = partial + (
                    ((data2.get("choices") or [{}])[0].get("message") or {}).get("content") or ""
                )
                rec["think_budget_hit"] = cut_think
                data.setdefault("usage", {})["completion_tokens"] = int(
                    (data.get("usage") or {}).get("completion_tokens") or 0
                ) + int((data2.get("usage") or {}).get("completion_tokens") or 0)
            # Qwen3's chat template opens <think> in the prompt, so the reply carries the thinking with only
            # the closing tag (or both tags). The thinking goes to the record, never into the answer or the
            # transcript (Qwen3 wants earlier turns without it).
            think = [str(ch["reasoning_content"])] if ch.get("reasoning_content") else []
            m = re.search(r"</think>", text) if thinking else None
            if m:
                think.append(re.sub(r"^\s*<think>", "", text[: m.start()]).strip())
                text = text[m.end() :]
            think += re.findall(r"<think>(.*?)</think>", text, flags=re.S)
            text = re.sub(r"<think>.*?</think>", "", text, flags=re.S).strip()
            if think:
                rec["thinking"] = "\n".join(t for t in think if t)[:8000]
            rec["result"] = text
            u = data.get("usage") or {}
            rec["usage"] = {
                "input_tokens": int(u.get("prompt_tokens") or 0),
                "cache_creation_input_tokens": 0,
                "cache_read_input_tokens": 0,
                "output_tokens": int(u.get("completion_tokens") or 0),
            }
            messages.append({"role": "assistant", "content": text})
            with open(transcript_path, "w") as transcript:
                json.dump(messages, transcript, ensure_ascii=False)
            break
        except urllib.error.HTTPError as e:
            body = e.read().decode(errors="replace")[:600]
            last = f"HTTP {e.code}: {body}"
            if e.code == 400 and "context" in body.lower() and len(messages) > 2:
                # context overflow: retry with only the first turn and the current one
                messages = messages[:2] + messages[-1:]
                payload["messages"] = messages
                continue
            if attempt < options.retries:
                time.sleep(3)
                continue
            break
        except Exception as e:
            last = f"{type(e).__name__}: {e}"
            if attempt < options.retries:
                time.sleep(3)
                continue
            break
    rec["duration_ms"] = int((time.time() - t0) * 1000)
    if not rec["result"] and last:
        rec["result"] = json.dumps({"type": "error", "message": last}, ensure_ascii=False)
    with open(options.out, "w", encoding="utf-8") as output:
        json.dump(rec, output, ensure_ascii=False)
