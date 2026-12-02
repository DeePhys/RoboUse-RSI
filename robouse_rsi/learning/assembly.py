"""Choose a model-backed learner or a method's programmatic implementation."""

from robouse_rsi.config.extensions import build_extension
from robouse_rsi.learning.distillation.experience import ExperienceDistiller
from robouse_rsi.learning.interfaces import ExperienceLearner


def build_learner(spec, services, *, default_role) -> ExperienceLearner:
    if "factory" in spec:
        return build_extension(spec, requires=("extract",), services=services)
    client = services.role(spec.get("role", default_role))
    return ExperienceDistiller(
        lambda payload, **options: client.call(payload, operation="generate", **options),
        instructions=spec.get("instructions", ""),
    )
