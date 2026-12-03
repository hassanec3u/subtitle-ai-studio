from __future__ import annotations

from typing import Any

import httpx

from app.providers.base import (
    ConnectionValidationResult,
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

ANTHROPIC_API_BASE = "https://api.anthropic.com/v1"
ANTHROPIC_VERSION = "2023-06-01"


class AnthropicTranslationProvider(TranslationProvider):
    provider_name = "anthropic"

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
            base_url=ANTHROPIC_API_BASE,
            timeout=self._timeout,
            transport=self._transport,
            headers={
                "x-api-key": self._api_key,
                "anthropic-version": ANTHROPIC_VERSION,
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
                response = client.get("/models", params={"limit": 100})
            if response.status_code != 200:
                return self.get_available_models()
            items = response.json().get("data") or []
            discovered = [
                str(item.get("id") or "").strip()
                for item in items
                if isinstance(item, dict) and str(item.get("id") or "").startswith("claude-")
            ]
            return discovered or self.get_available_models()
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
            "max_tokens": 2048,
            "temperature": 0.3,
            "system": system_prompt,
            "messages": [{"role": "user", "content": user_prompt}],
        }
        try:
            with self._client() as client:
                response = client.post("/messages", json=body)
        except httpx.HTTPError as exc:
            raise ProviderError(f"Erreur réseau Anthropic : {exc}", retryable=True) from exc
        if response.status_code != 200:
            raise ProviderError(
                f"Erreur Anthropic (HTTP {response.status_code}) : {response.text[:200]}",
                retryable=response.status_code in (429, 500, 502, 503, 504),
            )
        blocks = response.json().get("content") or []
        return "".join(
            str(b.get("text", ""))
            for b in blocks
            if isinstance(b, dict) and b.get("type") == "text"
        ).strip()

    def validate_connection(self) -> ConnectionValidationResult:
        if not self._api_key:
            return ConnectionValidationResult(
                ok=False,
                status="missing_key",
                message="Aucune clé API Anthropic Claude configurée.",
                provider_name=self.provider_name,
            )

        try:
            with self._client() as client:
                response = client.get("/models")
        except httpx.TimeoutException:
            return ConnectionValidationResult(
                ok=False,
                status="network_error",
                message="Délai dépassé lors de la connexion à l'API Anthropic.",
                provider_name=self.provider_name,
                model_checked=self._model,
            )
        except httpx.HTTPError as exc:
            return ConnectionValidationResult(
                ok=False,
                status="network_error",
                message=f"Erreur réseau Anthropic : {exc}",
                provider_name=self.provider_name,
                model_checked=self._model,
            )

        if response.status_code == 200:
            return ConnectionValidationResult(
                ok=True,
                status="connected",
                message=f"Connexion vérifiée avec Anthropic Claude (modèle {self._model}).",
                provider_name=self.provider_name,
                model_checked=self._model,
            )
        if response.status_code in (401, 403):
            return ConnectionValidationResult(
                ok=False,
                status="auth_error",
                message="Clé API Anthropic invalide ou accès refusé.",
                provider_name=self.provider_name,
                model_checked=self._model,
            )
        return ConnectionValidationResult(
            ok=False,
            status="api_error",
            message=f"Erreur API Anthropic (HTTP {response.status_code}).",
            provider_name=self.provider_name,
            model_checked=self._model,
        )

    def translate(self, request: TranslationBatchRequest) -> list[TranslatedCueResult]:
        model = request.model or self._model
        body: dict[str, Any] = {
            "model": model,
            "max_tokens": 4096,
            "temperature": self._temperature,
            "system": build_system_prompt(request),
            "messages": [
                {"role": "user", "content": build_user_payload(request)},
            ],
        }

        try:
            with self._client() as client:
                response = client.post("/messages", json=body)
        except httpx.TimeoutException as exc:
            raise ProviderError("Délai dépassé sur Anthropic Claude.", retryable=True) from exc
        except httpx.HTTPError as exc:
            raise ProviderError(f"Erreur réseau Anthropic Claude : {exc}", retryable=True) from exc

        if response.status_code in (401, 403):
            raise ProviderAuthError("Clé API Anthropic rejetée (authentification invalide).", status_code=response.status_code)
        if response.status_code == 429:
            raise build_rate_limit_error("Anthropic", response)
        if response.status_code >= 500:
            raise ProviderError(
                f"Erreur serveur Anthropic (HTTP {response.status_code}).",
                retryable=True,
                status_code=response.status_code,
            )
        if response.status_code != 200:
            raise ProviderError(
                f"Requête Anthropic refusée (HTTP {response.status_code}) : {response.text[:250]}",
                retryable=False,
                status_code=response.status_code,
            )

        data = response.json()
        blocks = data.get("content") or []
        text_parts = [
            str(block.get("text", ""))
            for block in blocks
            if isinstance(block, dict) and block.get("type") == "text"
        ]
        if not text_parts:
            raise ProviderResponseError("Anthropic Claude n'a retourné aucun texte.")
        return parse_translation_response("".join(text_parts), request.items)
