from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class SubtitleCueInput:
    """Immutable subtitle payload sent to a translation provider.

    Timestamps are intentionally excluded so AI providers cannot alter them.
    """

    id: str
    sequence_number: int
    text: str


@dataclass(frozen=True)
class TranslationBatchRequest:
    items: list[SubtitleCueInput]
    context_before: list[str] = field(default_factory=list)
    context_after: list[str] = field(default_factory=list)
    source_language: str = "en"
    target_language: str = "fr"
    style: str = "natural"
    register: str = "neutral"
    system_prompt: str = ""
    model: str | None = None
    extra_params: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class TranslatedCueResult:
    id: str
    translated_text: str


@dataclass(frozen=True)
class ConnectionValidationResult:
    ok: bool
    status: str
    message: str
    provider_name: str
    model_checked: str | None = None


@dataclass(frozen=True)
class TokenUsageSnapshot:
    """Exact token usage reported by an upstream LLM API response."""

    prompt_tokens: int = 0
    cached_tokens: int = 0
    completion_tokens: int = 0
    reasoning_tokens: int = 0
    total_tokens: int = 0
    model_used: str = ""
    duration_ms: int = 0


class TranslationProvider(ABC):
    """Common Provider Pattern contract implemented by every AI engine."""

    provider_name: str
    last_usage: TokenUsageSnapshot | None = None

    def pop_last_usage(self) -> TokenUsageSnapshot | None:
        usage = getattr(self, "last_usage", None)
        self.last_usage = None
        return usage

    @abstractmethod
    def translate(self, request: TranslationBatchRequest) -> list[TranslatedCueResult]:
        """Translate a contextual batch of subtitles and return structured results."""

    @abstractmethod
    def validate_connection(self) -> ConnectionValidationResult:
        """Verify API credentials and connectivity with the upstream provider."""

    @abstractmethod
    def get_available_models(self) -> list[str]:
        """Return the curated list of models supported by this provider."""

    def fetch_remote_models(self) -> list[str]:
        """Query the provider API to discover every model available to the configured key."""
        return self.get_available_models()

    def generate_text(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        model: str | None = None,
    ) -> str:
        """Generate free-form text (used for Pass 1 full-script Translation Bible)."""
        raise NotImplementedError(
            f"{self.provider_name} does not implement generate_text()."
        )
