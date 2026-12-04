import base64
import json
import os
import re
import time
import urllib.error
import urllib.request
from pathlib import Path

TOKEN_FILE = os.environ.get("OPENAI_API_TOKEN_FILE", "/etc/openai_api_token")
PROXY = os.environ.get("OPENAI_PROXY", "http://127.0.0.1:10809")
ENDPOINT = os.environ.get("OPENAI_RESPONSES_URL", "https://api.openai.com/v1/responses")


def text_of(data: dict) -> str:
    if data.get("output_text"):
        return data["output_text"]
    out = []
    for item in data.get("output", []):
        if item.get("type") != "message":
            continue
        for part in item.get("content", []):
            if part.get("type") in ("output_text", "text") and part.get("text"):
                out.append(part["text"])
    return "\n".join(out)


def _image_part(path):
    image_bytes = Path(path).read_bytes()
    mime = "image/png" if image_bytes[:8] == b"\x89PNG\r\n\x1a\n" else "image/jpeg"
    encoded = base64.b64encode(image_bytes).decode()
    return {"type": "input_image", "image_url": f"data:{mime};base64,{encoded}"}


def run_from_options(options):
    prompt = Path(options.prompt).read_text(encoding="utf-8", errors="replace")

    # Interleave example pictures with their text; the live image follows them.

    content = []
    for i, part in enumerate(re.split(r"\[\[IMAGE:([^\]]+)\]\]", prompt)):
        if i % 2 == 0:
            if part.strip():
                content.append({"type": "input_text", "text": part})
        elif os.path.exists(part):
            content.append(_image_part(part))
        else:
            content.append({"type": "input_text", "text": "(example picture unavailable)"})
    if not content:
        content = [{"type": "input_text", "text": prompt}]
    if options.image and os.path.exists(options.image):
        content.append(_image_part(options.image))

    payload = {
        "model": options.model,
        "reasoning": {"effort": options.effort},
        "input": [{"role": "user", "content": content}],
    }
    if options.resume:
        payload["previous_response_id"] = options.resume

    key = os.environ.get("OPENAI_API_KEY") or open(TOKEN_FILE).read().strip()
    opener = urllib.request.build_opener(
        urllib.request.ProxyHandler({"http": PROXY, "https": PROXY})
    )

    record = {"result": "", "session_id": "", "duration_ms": 0}
    started = time.time()
    last_error = None
    for attempt in range(options.retries + 1):
        try:
            request = urllib.request.Request(
                ENDPOINT,
                data=json.dumps(payload).encode(),
                headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
                method="POST",
            )
            with opener.open(request, timeout=options.timeout) as response:
                data = json.loads(response.read().decode())
            record["result"] = text_of(data)
            record["session_id"] = data.get("id") or ""
            usage = data.get("usage") or {}
            cached = int((usage.get("input_tokens_details") or {}).get("cached_tokens") or 0)
            record["usage"] = {
                "input_tokens": max(int(usage.get("input_tokens") or 0) - cached, 0),
                "cache_creation_input_tokens": 0,
                "cache_read_input_tokens": cached,
                "output_tokens": int(usage.get("output_tokens") or 0),
            }
            break
        except urllib.error.HTTPError as e:
            body = e.read().decode(errors="replace")[:600]
            last_error = f"HTTP {e.code}: {body}"
            # Retry without an expired or invalid continuation ID.
            if e.code in (400, 404) and payload.pop("previous_response_id", None):
                continue
            if e.code in (429, 500, 502, 503, 504) and attempt < options.retries:
                time.sleep(5 * (attempt + 1))
                continue
            break
        except Exception as e:
            last_error = f"{type(e).__name__}: {e}"
            if attempt < options.retries:
                time.sleep(5 * (attempt + 1))
                continue
            break
    record["duration_ms"] = int((time.time() - started) * 1000)
    if not record["result"] and last_error:
        # The driver recognizes this envelope as a hard failure.
        record["result"] = json.dumps({"type": "error", "message": last_error}, ensure_ascii=False)
    with open(options.out, "w", encoding="utf-8") as output:
        json.dump(record, output, ensure_ascii=False)
