from robouse_rsi.config.orchestration.extensions import validate_extension
from robouse_rsi.learning.distillation.experience import ExperienceDistiller
from robouse_rsi.learning.interfaces import ExperienceLearner
from robouse_rsi.utils.plugins import instantiate_extension


def build_learner(spec, services, *, default_role) -> ExperienceLearner:
    if "factory" in spec:
        return instantiate_extension(
            validate_extension(spec),
            spec.get("settings", {}),
            requires=("extract",),
            services=services,
        )
    client = services.role(spec.get("role", default_role))
    return ExperienceDistiller(
        lambda payload, **options: client.call(payload, operation="generate", **options),
        instructions=spec.get("instructions", ""),
    )
