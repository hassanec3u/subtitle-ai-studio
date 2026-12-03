from __future__ import annotations

import httpx

from app.providers.anthropic_provider import AnthropicTranslationProvider
from app.providers.base import TranslationProvider
from app.providers.gemini import GeminiTranslationProvider
from app.providers.openai_provider import OpenAITranslationProvider


PROVIDER_CLASSES: dict[str, type[TranslationProvider]] = {
    "gemini": GeminiTranslationProvider,
    "openai": OpenAITranslationProvider,
    "anthropic": AnthropicTranslationProvider,
}


def build_translation_provider(
    provider_name: str,
    api_key: str,
    model: str | None = None,
    temperature: float = 0.2,
    transport: httpx.BaseTransport | None = None,
) -> TranslationProvider:
    """Instantiate the requested AI provider through the shared TranslationProvider interface."""
    cls = PROVIDER_CLASSES.get(provider_name)
    if cls is None:
        raise ValueError(f"Fournisseur IA non supporté : '{provider_name}'.")
    return cls(
        api_key=api_key,
        model=model,
        temperature=temperature,
        transport=transport,
    )
