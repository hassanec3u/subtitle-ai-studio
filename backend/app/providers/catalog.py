from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ProviderMetadata:
    provider_name: str
    display_name: str
    vendor: str
    description: str
    default_model: str
    available_models: tuple[str, ...]
    supports_transcription: bool
    key_env_var: str
    docs_url: str


PROVIDER_CATALOG: dict[str, ProviderMetadata] = {
    "gemini": ProviderMetadata(
        provider_name="gemini",
        display_name="Google Gemini",
        vendor="Google DeepMind",
        description="Contexte étendu idéal pour analyser tout un film (Passe 1) et préserver la cohérence des dialogues.",
        default_model="gemini-2.5-flash",
        available_models=(
            "gemini-2.5-pro",
            "gemini-2.5-flash",
            "gemini-2.5-flash-lite",
            "gemini-2.0-flash",
        ),
        supports_transcription=False,
        key_env_var="GEMINI_API_KEY",
        docs_url="https://ai.google.dev/",
    ),
    "openai": ProviderMetadata(
        provider_name="openai",
        display_name="OpenAI",
        vendor="OpenAI",
        description="Traduction structurée JSON fiable sur toute la gamme GPT-6 (Luna, Terra, Sol, Astra), GPT-5 et GPT-4.1.",
        default_model="gpt-4.1-mini",
        available_models=(
            "gpt-6-luna",
            "gpt-6.2-luna",
            "gpt-6.1-terra",
            "gpt-6.2-sol",
            "gpt-6.1-sol",
            "gpt-6.2-astra",
            "gpt-5",
            "gpt-5-mini",
            "gpt-5-nano",
            "gpt-4.1",
            "gpt-4.1-mini",
            "gpt-4.1-nano",
            "gpt-4o",
            "gpt-4o-mini",
            "o4-mini",
            "o3-mini",
        ),
        supports_transcription=False,
        key_env_var="OPENAI_API_KEY",
        docs_url="https://platform.openai.com/docs",
    ),
    "anthropic": ProviderMetadata(
        provider_name="anthropic",
        display_name="Anthropic Claude",
        vendor="Anthropic",
        description="Excellente finesse stylistique et restitution naturelle des registres de langage et de l'argot en français.",
        default_model="claude-sonnet-4-20250514",
        available_models=(
            "claude-opus-4-20250514",
            "claude-sonnet-4-20250514",
            "claude-3-7-sonnet-20250219",
            "claude-3-5-sonnet-20241022",
            "claude-3-5-haiku-20241022",
        ),
        supports_transcription=False,
        key_env_var="ANTHROPIC_API_KEY",
        docs_url="https://docs.anthropic.com/",
    ),
}
