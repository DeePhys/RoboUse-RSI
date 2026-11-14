"""Schema-checked model calls, usable without an Agent or workflow."""

from openrsi.utils.validation.schema import validate_json_result


def generate_structured(service, payload, **options):
    value = service.call(payload, operation="generate", **options)
    return validate_json_result(value, payload["schema"])
