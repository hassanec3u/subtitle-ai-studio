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
    "openai": ProviderMetadata(
        provider_name="openai",
        display_name="OpenAI GPT-6",
        vendor="OpenAI",
        description="Traduction contextuelle en 2 passes propulsée exclusivement par la gamme OpenAI GPT-6 (Luna, Terra, Sol, Astra).",
        default_model="gpt-6-luna",
        available_models=(
            "gpt-6-luna",
            "gpt-6.2-luna",
            "gpt-6.1-terra",
            "gpt-6-sol",
            "gpt-6.1-sol",
            "gpt-6.2-sol",
            "gpt-6-astra",
            "gpt-6.2-astra",
        ),
        supports_transcription=False,
        key_env_var="OPENAI_API_KEY",
        docs_url="https://platform.openai.com/docs",
    ),
}
