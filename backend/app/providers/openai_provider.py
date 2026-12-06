from __future__ import annotations

import time
from typing import Any

import httpx

from app.providers.base import (
    ConnectionValidationResult,
    TokenUsageSnapshot,
    TranslatedCueResult,
    TranslationBatchRequest,
    TranslationProvider,
)
from app.providers.catalog import PROVIDER_CATALOG
from app.providers.protocol import (
    ProviderAuthError,
    ProviderError,
    ProviderRateLimitError,
    ProviderResponseError,
    build_rate_limit_error,
    build_system_prompt,
    build_user_payload,
    parse_translation_response,
)

OPENAI_API_BASE = "https://api.openai.com/v1"


OPENAI_EXCLUDED_TOKENS = (
    "realtime",
    "audio",
    "transcribe",
    "tts",
    "whisper",
    "embedding",
    "dall-e",
    "image",
    "moderation",
    "search-preview",
    "sora",
    "codex",
    "healthcare",
    "live",
    "rosalind",
)


def _is_reasoning_or_gpt5(model: str) -> bool:
    lower = model.lower()
    return (
        lower.startswith("o1")
        or lower.startswith("o3")
        or lower.startswith("o4")
        or lower.startswith("gpt-5")
        or lower.startswith("gpt-6")
        or lower.startswith("gpt-7")
    )


def _is_gpt6_family(model: str) -> bool:
    return model.lower().startswith("gpt-6")


def _extract_openai_usage(
    data: dict[str, Any],
    fallback_model: str,
    duration_ms: int,
) -> TokenUsageSnapshot | None:
    usage = data.get("usage")
    if not isinstance(usage, dict):
        return None
    prompt_tokens = int(usage.get("prompt_tokens") or 0)
    completion_tokens = int(usage.get("completion_tokens") or 0)
    total_tokens = int(usage.get("total_tokens") or (prompt_tokens + completion_tokens))
    prompt_details = usage.get("prompt_tokens_details") or {}
    cached_tokens = int(prompt_details.get("cached_tokens") or 0) if isinstance(prompt_details, dict) else 0
    completion_details = usage.get("completion_tokens_details") or {}
    reasoning_tokens = (
        int(completion_details.get("reasoning_tokens") or 0)
        if isinstance(completion_details, dict)
        else 0
    )
    model_used = str(data.get("model") or fallback_model).strip() or fallback_model
    return TokenUsageSnapshot(
        prompt_tokens=max(0, prompt_tokens),
        cached_tokens=max(0, min(cached_tokens, prompt_tokens)),
        completion_tokens=max(0, completion_tokens),
        reasoning_tokens=max(0, min(reasoning_tokens, completion_tokens)),
        total_tokens=max(0, total_tokens),
        model_used=model_used,
        duration_ms=max(0, duration_ms),
    )


class OpenAITranslationProvider(TranslationProvider):
    provider_name = "openai"

    def __init__(
        self,
        api_key: str,
        model: str | None = None,
        temperature: float = 0.2,
        timeout: float = 60.0,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        meta = PROVIDER_CATALOG[self.provider_name]
        self._api_key = api_key.strip()
        self._model = model or meta.default_model
        self._temperature = temperature
        self._timeout = timeout
        self._transport = transport

    def _client(self) -> httpx.Client:
        return httpx.Client(
            base_url=OPENAI_API_BASE,
            timeout=self._timeout,
            transport=self._transport,
            headers={
                "Authorization": f"Bearer {self._api_key}",
                "Content-Type": "application/json",
            },
        )

    def get_available_models(self) -> list[str]:
        return list(PROVIDER_CATALOG[self.provider_name].available_models)

    def fetch_remote_models(self) -> list[str]:
        if not self._api_key:
            return self.get_available_models()
        try:
            with self._client() as client:
                response = client.get("/models")
            if response.status_code != 200:
                return self.get_available_models()
            items = response.json().get("data") or []
            discovered: list[str] = []
            for item in items:
                if not isinstance(item, dict):
                    continue
                mid = str(item.get("id") or "").strip()
                lower = mid.lower()
                if not lower.startswith("gpt-6"):
                    continue
                if any(tok in lower for tok in OPENAI_EXCLUDED_TOKENS):
                    continue
                discovered.append(mid)
            # Keep curated order first, then any additional discovered models sorted descending
            curated = list(PROVIDER_CATALOG[self.provider_name].available_models)
            discovered_set = set(discovered)
            ordered = [m for m in curated if m in discovered_set] + sorted(
                discovered_set - set(curated), reverse=True
            )
            return ordered or self.get_available_models()
        except httpx.HTTPError:
            return self.get_available_models()

    def generate_text(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        model: str | None = None,
    ) -> str:
        target_model = model or self._model
        body: dict[str, Any] = {
            "model": target_model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        }
        if not _is_reasoning_or_gpt5(target_model):
            body["temperature"] = 0.3
        self.last_usage = None
        t0 = time.perf_counter()
        try:
            with self._client() as client:
                response = client.post("/chat/completions", json=body)
        except httpx.HTTPError as exc:
            raise ProviderError(f"Erreur réseau OpenAI : {exc}", retryable=True) from exc
        elapsed_ms = int((time.perf_counter() - t0) * 1000)
        if response.status_code != 200:
            raise ProviderError(
                f"Erreur OpenAI (HTTP {response.status_code}) : {response.text[:200]}",
                retryable=response.status_code in (429, 500, 502, 503, 504),
            )
        data = response.json()
        self.last_usage = _extract_openai_usage(data, target_model, elapsed_ms)
        choices = data.get("choices") or []
        if not choices:
            return ""
        return str(choices[0].get("message", {}).get("content", "")).strip()

    def validate_connection(self) -> ConnectionValidationResult:
        if not self._api_key:
            return ConnectionValidationResult(
                ok=False,
                status="missing_key",
                message="Aucune clé API OpenAI configurée.",
                provider_name=self.provider_name,
            )

        try:
            with self._client() as client:
                response = client.get(f"/models/{self._model}")
        except httpx.TimeoutException:
            return ConnectionValidationResult(
                ok=False,
                status="network_error",
                message="Délai dépassé lors de la connexion à l'API OpenAI.",
                provider_name=self.provider_name,
                model_checked=self._model,
            )
        except httpx.HTTPError as exc:
            return ConnectionValidationResult(
                ok=False,
                status="network_error",
                message=f"Erreur réseau OpenAI : {exc}",
                provider_name=self.provider_name,
                model_checked=self._model,
            )

        if response.status_code == 200:
            return ConnectionValidationResult(
                ok=True,
                status="connected",
                message=f"Connexion vérifiée avec OpenAI (modèle {self._model}).",
                provider_name=self.provider_name,
                model_checked=self._model,
            )
        if response.status_code in (401, 403):
            return ConnectionValidationResult(
                ok=False,
                status="auth_error",
                message="Clé API OpenAI invalide ou autorisations insuffisantes.",
                provider_name=self.provider_name,
                model_checked=self._model,
            )
        if response.status_code == 404:
            return ConnectionValidationResult(
                ok=False,
                status="model_error",
                message=f"Modèle '{self._model}' non accessible avec cette clé OpenAI.",
                provider_name=self.provider_name,
                model_checked=self._model,
            )
        return ConnectionValidationResult(
            ok=False,
            status="api_error",
            message=f"Erreur API OpenAI (HTTP {response.status_code}).",
            provider_name=self.provider_name,
            model_checked=self._model,
        )

    def translate(self, request: TranslationBatchRequest) -> list[TranslatedCueResult]:
        model = request.model or self._model
        body: dict[str, Any] = {
            "model": model,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": build_system_prompt(request)},
                {"role": "user", "content": build_user_payload(request)},
            ],
        }
        if not _is_reasoning_or_gpt5(model):
            body["temperature"] = self._temperature
        elif _is_gpt6_family(model):
            # Keep GPT-6 batch subtitle translation fast & economical while preserving strong fluency
            body["reasoning_effort"] = "low"

        self.last_usage = None
        t0 = time.perf_counter()
        try:
            with self._client() as client:
                response = client.post("/chat/completions", json=body)
        except httpx.TimeoutException as exc:
            raise ProviderError("Délai dépassé sur OpenAI.", retryable=True) from exc
        except httpx.HTTPError as exc:
            raise ProviderError(f"Erreur réseau OpenAI : {exc}", retryable=True) from exc
        elapsed_ms = int((time.perf_counter() - t0) * 1000)

        if response.status_code in (401, 403):
            raise ProviderAuthError("Clé API OpenAI rejetée (authentification invalide).", status_code=response.status_code)
        if response.status_code == 429:
            raise build_rate_limit_error("OpenAI", response)
        if response.status_code >= 500:
            raise ProviderError(
                f"Erreur serveur OpenAI (HTTP {response.status_code}).",
                retryable=True,
                status_code=response.status_code,
            )
        if response.status_code != 200:
            raise ProviderError(
                f"Requête OpenAI refusée (HTTP {response.status_code}) : {response.text[:250]}",
                retryable=False,
                status_code=response.status_code,
            )

        data = response.json()
        self.last_usage = _extract_openai_usage(data, model, elapsed_ms)
        choices = data.get("choices") or []
        if not choices:
            raise ProviderResponseError("OpenAI n'a retourné aucune réponse.")
        raw_text = str(choices[0].get("message", {}).get("content", ""))
        return parse_translation_response(raw_text, request.items)
