"""Provider-independent structured generation input shared by context and services."""

from typing import TypedDict


class GenerationInput(TypedDict):
    """Provider-neutral structured request; images are paths or data URLs in order.

    Context builders own evidence/instructions. Services encode API messages,
    credentials, transport settings and session continuation.
    """

    prompt: str
    images: list[str]
    schema: dict
