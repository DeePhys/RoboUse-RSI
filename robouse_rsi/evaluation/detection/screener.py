"""Risk screening with injected model inference; no endpoint or process ownership."""

import re

from robouse_rsi.config.detection import ScreeningSettings
from robouse_rsi.context.assembly.screening import screen_messages
from robouse_rsi.evaluation.detection.types import DetectionInput, DetectionOutput

_BRACKETED = re.compile(r"\[[^\]]*\]")
_WIDTH_FIELD = 4


def rule_hit(telemetry_text: str, task: str = "", *, settings=ScreeningSettings()) -> bool:
    """PnP* tasks: some width(mm) among the newest settings.rule_rows chunks of the table is < 12. Other tasks: always False."""
    if not (settings.task_name or task).startswith("PnP"):
        return False
    rows = [line for line in telemetry_text.splitlines() if re.match(r"^\d+\s+\d+-\d+", line)]
    for line in rows[-settings.rule_rows :]:
        try:
            if float(_BRACKETED.sub(" ", line).split()[_WIDTH_FIELD]) < (
                settings.mug_empty_mm
                if "Mug" in (settings.task_name or task)
                else settings.empty_mm
            ):  # mug-handle grasps read 6-12 mm, so for mug tasks only below 4 mm counts as empty
                return True
        except (ValueError, IndexError):
            pass
    return False


def telemetry_rule(
    telemetry_text: str, task: str, family: str = "", *, settings=ScreeningSettings()
) -> bool:
    if family not in ("robotwin", "robodojo"):
        return rule_hit(telemetry_text, task, settings=settings)
    rows = [line for line in telemetry_text.splitlines() if re.match(r"^\d+\s+\d+-\d+", line)]
    for line in rows[-settings.rule_rows :]:
        match = re.match(r"^\d+\s+\d+-\d+\s+\([^)]*\)\s+\([^)]*\)\s+([\d.]+)\s*/\s*([\d.]+)", line)
        if match and min(float(match.group(1)), float(match.group(2))) <= settings.closed_opening:
            return True
    return False


def parse_score(text: str) -> tuple[int, str]:
    """A missing/ambiguous/out-of-range score is never evidence of normal progress."""
    text = re.sub(r"<think>.*?</think>", "", str(text), flags=re.S)
    risks = re.findall(r"^RISK:[ \t]*([^\n]*)$", text, re.M)
    reasons = re.findall(r"^WHY:\s*(\S[^\n]*)$", text, re.M)
    if len(risks) != 1 or len(reasons) != 1 or not re.fullmatch(r"10|[0-9]", risks[0].strip()):
        raise ValueError("expected one RISK integer 0-10 and one WHY line")
    return int(risks[0]), reasons[0].strip()


def score(
    image_bytes,
    telemetry_text,
    task,
    prev_verdicts=None,
    *,
    service,
    settings=ScreeningSettings(),
    retries=None,
    family="",
    mime=None,
):
    messages = screen_messages(
        image_bytes,
        telemetry_text,
        task,
        prev_verdicts,
        family=family,
        mime=mime,
        settings=settings,
    )
    last = None
    for _ in range((settings.retries if retries is None else retries) + 1):
        try:
            body = service.call(
                messages,
                operation="generate",
                temperature=0.0,
                max_tokens=settings.max_tokens,
                chat_template_kwargs={"enable_thinking": False},
            )
            risk, why = parse_score(body["choices"][0]["message"]["content"])
            transport = body.get("_transport", {})
            return risk, why, transport.get("port"), transport.get("elapsed_s", 0.0)
        except Exception as exc:
            last = exc
    raise RuntimeError(f"screener response unavailable or invalid: {last}")


def screen(
    image_bytes,
    telemetry_text,
    task,
    prev_verdicts=None,
    *,
    service,
    settings=ScreeningSettings(),
    **options,
):
    """Legacy supervisor envelope: flag means request review, never confirmed failure."""
    hit = telemetry_rule(telemetry_text, task, options.get("family", ""), settings=settings)
    try:
        risk, why, port, dt = score(
            image_bytes,
            telemetry_text,
            task,
            prev_verdicts,
            service=service,
            settings=settings,
            **options,
        )
    except Exception as exc:
        return {
            "flag": True,
            "risk": None,
            "rule_hit": hit,
            "why": f"{type(exc).__name__}: {exc}",
            "port": None,
            "dt": None,
            "source": "fail_closed",
        }
    return {
        "flag": hit or risk >= settings.threshold,
        "risk": risk,
        "rule_hit": hit,
        "why": why,
        "port": port,
        "dt": round(dt, 3),
        "source": "screener",
    }


def detect(request: DetectionInput, **kwargs) -> DetectionOutput:
    if request.image is None:
        raise ValueError("screening requires request.image")
    kwargs.setdefault("family", str(request.metadata.get("family", "")))
    result = screen(request.image, request.telemetry, request.task, list(request.history), **kwargs)
    failed = result.get("source") == "fail_closed"
    return DetectionOutput(
        detected=None if failed else bool(result["flag"]),
        confidence=None,
        reason=str(result["why"]),
        category="failure_risk",
        risk=result.get("risk"),
        status="error" if failed else "ok",
        source="fail_closed" if failed else "rule_screener",
        details=result,
    )
