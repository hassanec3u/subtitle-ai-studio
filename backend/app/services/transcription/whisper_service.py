from __future__ import annotations

import logging
import re
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import decrypt_secret
from app.models import AIProvider

logger = logging.getLogger(__name__)

DEFAULT_OPENAI_BASE = "https://api.openai.com/v1"
CONTROL_CHARS_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")

WHISPER_LANG_TO_ISO: dict[str, str] = {
    "english": "en",
    "french": "fr",
    "spanish": "es",
    "german": "de",
    "italian": "it",
    "portuguese": "pt",
    "japanese": "ja",
    "korean": "ko",
}


class TranscriptionSetupError(ValueError):
    """Raised when Whisper transcription credentials or endpoint are not configured."""


class TranscriptionApiError(RuntimeError):
    """Raised when the upstream Whisper transcription API returns an error."""

    def __init__(self, message: str, *, retryable: bool = False):
        super().__init__(message)
        self.retryable = retryable


@dataclass(frozen=True)
class WhisperConfig:
    base_url: str
    api_key: str
    model: str
    source: str


@dataclass(frozen=True)
class TranscribedCue:
    start_time: int
    end_time: int
    text: str


@dataclass(frozen=True)
class SegmentTranscriptionResult:
    cues: list[TranscribedCue]
    detected_language: str | None


def normalize_whisper_language(raw: str | None) -> str | None:
    if not raw:
        return None
    cleaned = raw.strip().lower()
    if len(cleaned) == 2:
        return cleaned
    return WHISPER_LANG_TO_ISO.get(cleaned, cleaned[:16])


def resolve_whisper_config(db: Session) -> WhisperConfig:
    """Resolve Whisper API endpoint & key from env override or stored OpenAI provider."""
    settings = get_settings()
    base_url = (settings.whisper_api_base_url or DEFAULT_OPENAI_BASE).strip().rstrip("/")
    model = (settings.whisper_model or "whisper-1").strip()

    if settings.whisper_api_key.strip():
        return WhisperConfig(
            base_url=base_url,
            api_key=settings.whisper_api_key.strip(),
            model=model,
            source="env_whisper_api_key",
        )

    openai_row = db.scalar(
        select(AIProvider).where(AIProvider.provider_name == "openai")
    )
    if openai_row and openai_row.encrypted_api_key:
        try:
            key = decrypt_secret(openai_row.encrypted_api_key)
        except ValueError as exc:
            raise TranscriptionSetupError(
                "Impossible de déchiffrer la clé API OpenAI enregistrée pour Whisper."
            ) from exc
        if key.strip():
            return WhisperConfig(
                base_url=base_url,
                api_key=key.strip(),
                model=model,
                source="openai_provider",
            )

    # Allow keyless local OpenAI-compatible Whisper servers (e.g., faster-whisper-server)
    if base_url != DEFAULT_OPENAI_BASE:
        return WhisperConfig(
            base_url=base_url,
            api_key="",
            model=model,
            source="custom_local_whisper",
        )

    raise TranscriptionSetupError(
        "Aucune clé Whisper configurée. Ajoutez votre clé API OpenAI dans « Moteurs IA » "
        "ou configurez WHISPER_API_BASE_URL / WHISPER_API_KEY dans .env."
    )


class WhisperTranscriptionClient:
    """Client for OpenAI-compatible `/audio/transcriptions` Whisper endpoints."""

    def __init__(
        self,
        config: WhisperConfig,
        *,
        timeout: float = 300.0,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self._config = config
        self._timeout = timeout
        self._transport = transport

    def transcribe_file(
        self,
        audio_path: Path,
        *,
        offset_ms: int = 0,
        language: str | None = None,
        max_attempts: int = 3,
        base_backoff_seconds: float = 1.5,
    ) -> SegmentTranscriptionResult:
        headers: dict[str, str] = {}
        if self._config.api_key:
            headers["Authorization"] = f"Bearer {self._config.api_key}"

        form_data: dict[str, str] = {
            "model": self._config.model,
            "response_format": "verbose_json",
        }
        if language and language.lower() not in ("", "auto"):
            form_data["language"] = language.lower()

        last_err: Exception | None = None
        for attempt in range(1, max_attempts + 1):
            try:
                audio_bytes = audio_path.read_bytes()
                with httpx.Client(
                    base_url=self._config.base_url,
                    timeout=self._timeout,
                    transport=self._transport,
                    headers=headers,
                ) as client:
                    response = client.post(
                        "/audio/transcriptions",
                        data=form_data,
                        files={"file": (audio_path.name, audio_bytes, "audio/mpeg")},
                    )
            except httpx.TimeoutException as exc:
                last_err = TranscriptionApiError(
                    "Délai dépassé lors de la transcription Whisper.", retryable=True
                )
                if attempt < max_attempts:
                    time.sleep(base_backoff_seconds * (2 ** (attempt - 1)))
                    continue
                raise last_err from exc
            except httpx.HTTPError as exc:
                last_err = TranscriptionApiError(
                    f"Erreur réseau vers l'API Whisper : {exc}", retryable=True
                )
                if attempt < max_attempts:
                    time.sleep(base_backoff_seconds * (2 ** (attempt - 1)))
                    continue
                raise last_err from exc

            if response.status_code in (401, 403):
                raise TranscriptionApiError(
                    "Clé API Whisper / OpenAI rejetée (authentification invalide).",
                    retryable=False,
                )
            if response.status_code == 429 or response.status_code >= 500:
                last_err = TranscriptionApiError(
                    f"Erreur temporaire de l'API Whisper (HTTP {response.status_code}).",
                    retryable=True,
                )
                if attempt < max_attempts:
                    logger.warning(
                        "Whisper HTTP %d (attempt %d/%d), retrying...",
                        response.status_code,
                        attempt,
                        max_attempts,
                    )
                    time.sleep(base_backoff_seconds * (2 ** (attempt - 1)))
                    continue
                raise last_err
            if response.status_code != 200:
                raise TranscriptionApiError(
                    f"Requête Whisper refusée (HTTP {response.status_code}) : {response.text[:250]}",
                    retryable=False,
                )

            payload: dict[str, Any] = response.json()
            return self._parse_verbose_json(payload, offset_ms=offset_ms)

        assert last_err is not None
        raise last_err

    @staticmethod
    def _parse_verbose_json(
        payload: dict[str, Any],
        *,
        offset_ms: int,
    ) -> SegmentTranscriptionResult:
        detected = normalize_whisper_language(payload.get("language"))
        raw_segments = payload.get("segments")
        cues: list[TranscribedCue] = []

        if isinstance(raw_segments, list) and raw_segments:
            for seg in raw_segments:
                if not isinstance(seg, dict):
                    continue
                text = CONTROL_CHARS_RE.sub("", str(seg.get("text", ""))).strip()
                if not text:
                    continue
                start_sec = float(seg.get("start", 0.0) or 0.0)
                end_sec = float(seg.get("end", start_sec) or start_sec)
                start_ms = max(0, int(round(start_sec * 1000)) + offset_ms)
                end_ms = max(start_ms, int(round(end_sec * 1000)) + offset_ms)
                cues.append(TranscribedCue(start_time=start_ms, end_time=end_ms, text=text))
        else:
            fallback_text = CONTROL_CHARS_RE.sub("", str(payload.get("text", ""))).strip()
            if fallback_text:
                duration_sec = float(payload.get("duration", 2.0) or 2.0)
                cues.append(
                    TranscribedCue(
                        start_time=max(0, offset_ms),
                        end_time=max(offset_ms, offset_ms + int(round(duration_sec * 1000))),
                        text=fallback_text,
                    )
                )

        return SegmentTranscriptionResult(cues=cues, detected_language=detected)
