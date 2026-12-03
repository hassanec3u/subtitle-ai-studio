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

GEMINI_API_BASE = "https://generativelanguage.googleapis.com/v1beta"


class GeminiTranslationProvider(TranslationProvider):
    provider_name = "gemini"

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
            base_url=GEMINI_API_BASE,
            timeout=self._timeout,
            transport=self._transport,
            headers={
                "x-goog-api-key": self._api_key,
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
                response = client.get("/models", params={"pageSize": 100})
            if response.status_code != 200:
                return self.get_available_models()
            models_raw = response.json().get("models") or []
            discovered: list[str] = []
            for item in models_raw:
                if not isinstance(item, dict):
                    continue
                methods = item.get("supportedGenerationMethods") or []
                if "generateContent" not in methods:
                    continue
                name = str(item.get("name") or "").removeprefix("models/")
                if name.startswith("gemini-") and "embedding" not in name and "aqa" not in name:
                    discovered.append(name)
            return sorted(set(discovered), reverse=True) or self.get_available_models()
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
            "systemInstruction": {"parts": [{"text": system_prompt}]},
            "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
            "generationConfig": {"temperature": 0.3},
        }
        try:
            with self._client() as client:
                response = client.post(f"/models/{target_model}:generateContent", json=body)
        except httpx.HTTPError as exc:
            raise ProviderError(f"Erreur réseau Google Gemini : {exc}", retryable=True) from exc
        if response.status_code != 200:
            raise ProviderError(
                f"Erreur Google Gemini (HTTP {response.status_code}) : {response.text[:200]}",
                retryable=response.status_code in (429, 500, 502, 503, 504),
            )
        candidates = response.json().get("candidates") or []
        if not candidates:
            return ""
        parts = candidates[0].get("content", {}).get("parts") or []
        return "".join(str(p.get("text", "")) for p in parts).strip()

    def validate_connection(self) -> ConnectionValidationResult:
        if not self._api_key:
            return ConnectionValidationResult(
                ok=False,
                status="missing_key",
                message="Aucune clé API Google Gemini configurée.",
                provider_name=self.provider_name,
            )

        try:
            with self._client() as client:
                response = client.get(f"/models/{self._model}")
        except httpx.TimeoutException:
            return ConnectionValidationResult(
                ok=False,
                status="network_error",
                message="Délai dépassé lors de la connexion à l'API Google Gemini.",
                provider_name=self.provider_name,
                model_checked=self._model,
            )
        except httpx.HTTPError as exc:
            return ConnectionValidationResult(
                ok=False,
                status="network_error",
                message=f"Erreur réseau Google Gemini : {exc}",
                provider_name=self.provider_name,
                model_checked=self._model,
            )

        if response.status_code == 200:
            return ConnectionValidationResult(
                ok=True,
                status="connected",
                message=f"Connexion vérifiée avec Google Gemini (modèle {self._model}).",
                provider_name=self.provider_name,
                model_checked=self._model,
            )
        if response.status_code in (400, 401, 403):
            return ConnectionValidationResult(
                ok=False,
                status="auth_error",
                message="Clé API Google Gemini invalide ou accès refusé au modèle.",
                provider_name=self.provider_name,
                model_checked=self._model,
            )
        if response.status_code == 404:
            return ConnectionValidationResult(
                ok=False,
                status="model_error",
                message=f"Modèle '{self._model}' introuvable sur l'API Google Gemini.",
                provider_name=self.provider_name,
                model_checked=self._model,
            )
        return ConnectionValidationResult(
            ok=False,
            status="api_error",
            message=f"Erreur API Google Gemini (HTTP {response.status_code}).",
            provider_name=self.provider_name,
            model_checked=self._model,
        )

    def translate(self, request: TranslationBatchRequest) -> list[TranslatedCueResult]:
        model = request.model or self._model
        body: dict[str, Any] = {
            "systemInstruction": {
                "parts": [{"text": build_system_prompt(request)}]
            },
            "contents": [
                {
                    "role": "user",
                    "parts": [{"text": build_user_payload(request)}],
                }
            ],
            "generationConfig": {
                "temperature": self._temperature,
                "responseMimeType": "application/json",
                "responseSchema": {
                    "type": "OBJECT",
                    "properties": {
                        "translations": {
                            "type": "ARRAY",
                            "items": {
                                "type": "OBJECT",
                                "properties": {
                                    "id": {"type": "STRING"},
                                    "translated_text": {"type": "STRING"},
                                },
                                "required": ["id", "translated_text"],
                            },
                        }
                    },
                    "required": ["translations"],
                },
            },
        }

        try:
            with self._client() as client:
                response = client.post(f"/models/{model}:generateContent", json=body)
        except httpx.TimeoutException as exc:
            raise ProviderError("Délai dépassé sur Google Gemini.", retryable=True) from exc
        except httpx.HTTPError as exc:
            raise ProviderError(f"Erreur réseau Google Gemini : {exc}", retryable=True) from exc

        if response.status_code in (401, 403):
            raise ProviderAuthError("Clé API Google Gemini rejetée (authentification invalide).", status_code=response.status_code)
        if response.status_code == 429:
            raise build_rate_limit_error("Google Gemini", response)
        if response.status_code >= 500:
            raise ProviderError(
                f"Erreur serveur Google Gemini (HTTP {response.status_code}).",
                retryable=True,
                status_code=response.status_code,
            )
        if response.status_code != 200:
            raise ProviderError(
                f"Requête Google Gemini refusée (HTTP {response.status_code}) : {response.text[:250]}",
                retryable=False,
                status_code=response.status_code,
            )

        data = response.json()
        candidates = data.get("candidates") or []
        if not candidates:
            raise ProviderResponseError("Google Gemini n'a retourné aucun candidat de traduction.")
        parts = candidates[0].get("content", {}).get("parts") or []
        raw_text = "".join(str(part.get("text", "")) for part in parts)
        return parse_translation_response(raw_text, request.items)
