"""Build supervision rules separately from the loop and robot execution."""

from pathlib import Path

from robouse_rsi.utils.paths import PACKAGE_ROOT
from robouse_rsi.utils.plugins import load_factory


def reviewer_config_path(value):
    """Resolve a reviewer file, including bundled paths in older launch recipes."""
    path = Path(value).expanduser().resolve()
    recipes = PACKAGE_ROOT / "recipes"
    if path.parent == recipes / "experiments" and not path.exists():
        moved = recipes / "supervision" / path.name
        if moved.is_file():
            return moved
    return path


def _build(spec, default, **inputs):
    if spec is None:
        spec = {"factory": default}
    if not isinstance(spec, dict) or set(spec) - {"factory", "settings"}:
        raise ValueError("Supervision extension requires factory and optional settings")
    settings = spec.get("settings", {})
    if not isinstance(settings, dict) or set(settings) & inputs.keys():
        raise ValueError("Extension settings cannot replace runtime inputs")
    return load_factory(spec.get("factory"))(**inputs, **settings)


def build_criteria(spec=None, *, threshold=7, confirmations=2):
    rule = _build(
        spec,
        "robouse_rsi.orchestration.rules:ConsecutiveRisk",
        threshold=threshold,
        confirmations=confirmations,
    )
    if not callable(getattr(rule, "update", None)):
        raise ValueError("Supervision criteria must implement update(verdict)")
    return rule


def build_recovery(spec=None, *, review, verification=False):
    strategy = _build(
        spec,
        "robouse_rsi.orchestration.recovery.planning.window_review:PlanReviewStrategy",
        review=review,
        verification=verification,
    )
    if not callable(getattr(strategy, "intervene", None)):
        raise ValueError("Recovery strategy must implement intervene(request)")
    return strategy


def example_loader(supervision):
    """Resolve the example policy for one-shot review, including saved Spotter settings."""
    return load_factory(
        supervision.get(
            "example_loader", "robouse_rsi.methods.spotter.examples:load_supervision_examples"
        )
    )


def validate_extensions(supervision):
    if supervision.get("one_shot") or "example_loader" in supervision:
        example_loader(supervision)
    build_criteria(
        supervision.get("criteria"),
        threshold=supervision.get("risk_threshold", 7),
        confirmations=supervision.get("confirm_windows", 2),
    )
    build_recovery(supervision.get("recovery"), review=lambda request: None)
