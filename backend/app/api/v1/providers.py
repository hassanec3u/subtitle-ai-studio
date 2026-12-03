from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_db
from app.core.security import decrypt_secret, encrypt_secret, mask_api_key
from app.models import AIProvider
from app.providers.catalog import PROVIDER_CATALOG, ProviderMetadata
from app.providers.factory import build_translation_provider
from app.schemas import (
    AIProviderRead,
    AIProviderTestResponse,
    AIProviderToggle,
    AIProviderUpdate,
)

router = APIRouter(prefix="/providers", tags=["AI Providers"])


def ensure_default_providers(db: Session) -> None:
    """Idempotently create database records for every provider in the catalog."""
    existing = set(db.scalars(select(AIProvider.provider_name)).all())
    created = False
    for name, meta in PROVIDER_CATALOG.items():
        if name not in existing:
            db.add(
                AIProvider(
                    provider_name=name,
                    encrypted_api_key="",
                    active=False,
                    configuration={"model": meta.default_model, "temperature": 0.2},
                )
            )
            created = True
    if created:
        db.commit()


def _serialize_provider(row: AIProvider, meta: ProviderMetadata) -> AIProviderRead:
    has_key = bool(row.encrypted_api_key)
    masked: str | None = None
    connection_status = "unconfigured"

    if has_key:
        try:
            plain = decrypt_secret(row.encrypted_api_key)
            masked = mask_api_key(plain)
            connection_status = "key_saved" if row.active else "disabled"
        except ValueError:
            masked = "•••••••• (clé invalide)"
            connection_status = "key_error"

    config = dict(row.configuration or {})
    raw_selected = str(config.get("model") or meta.default_model).strip()
    selected_model = raw_selected if raw_selected.lower().startswith("gpt-6") else meta.default_model
    cached_models = config.get("cached_models")
    filtered_cached = [
        str(m).strip()
        for m in (cached_models if isinstance(cached_models, list) else [])
        if str(m).strip().lower().startswith("gpt-6")
        and not any(
            tok in str(m).strip().lower()
            for tok in ("healthcare", "live", "realtime", "audio", "image", "rosalind")
        )
    ]
    merged_models: list[str] = []
    seen: set[str] = set()
    sources = list(meta.available_models) + filtered_cached + [selected_model]
    for m in sources:
        name = str(m).strip()
        if name and name not in seen:
            seen.add(name)
            merged_models.append(name)

    return AIProviderRead(
        provider_name=meta.provider_name,
        display_name=meta.display_name,
        vendor=meta.vendor,
        description=meta.description,
        active=row.active,
        has_api_key=has_key,
        masked_api_key=masked,
        default_model=meta.default_model,
        selected_model=selected_model,
        available_models=merged_models,
        supports_transcription=meta.supports_transcription,
        configuration=config,
        connection_status=connection_status,
        docs_url=meta.docs_url,
        updated_at=row.updated_at,
    )


def _get_provider_or_404(db: Session, provider_name: str) -> tuple[AIProvider, ProviderMetadata]:
    meta = PROVIDER_CATALOG.get(provider_name)
    if meta is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Moteur IA non supporté : '{provider_name}'.",
        )
    ensure_default_providers(db)
    row = db.scalar(select(AIProvider).where(AIProvider.provider_name == provider_name))
    assert row is not None
    return row, meta


@router.get("", response_model=list[AIProviderRead])
def list_providers(db: Session = Depends(get_db)) -> list[AIProviderRead]:
    ensure_default_providers(db)
    rows = {
        row.provider_name: row
        for row in db.scalars(select(AIProvider)).all()
    }
    return [
        _serialize_provider(rows[name], meta)
        for name, meta in PROVIDER_CATALOG.items()
        if name in rows
    ]


@router.put("/{provider_name}", response_model=AIProviderRead)
def update_provider(
    provider_name: str,
    payload: AIProviderUpdate,
    db: Session = Depends(get_db),
) -> AIProviderRead:
    row, meta = _get_provider_or_404(db, provider_name)

    if payload.clear_api_key:
        row.encrypted_api_key = ""
        row.active = False
    elif payload.api_key is not None:
        cleaned = payload.api_key.strip()
        if len(cleaned) < 8:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="La clé API semble trop courte (8 caractères minimum).",
            )
        row.encrypted_api_key = encrypt_secret(cleaned)

    config = dict(row.configuration or {})
    if payload.selected_model is not None:
        cleaned_model = payload.selected_model.strip()
        if not cleaned_model:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Le nom du modèle ne peut pas être vide.",
            )
        config["model"] = cleaned_model

    if payload.configuration is not None:
        config.update(payload.configuration)

    row.configuration = config

    if payload.active is not None:
        if payload.active and not row.encrypted_api_key:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Enregistrez une clé API avant d'activer ce fournisseur.",
            )
        row.active = payload.active

    db.commit()
    db.refresh(row)
    return _serialize_provider(row, meta)


@router.patch("/{provider_name}/toggle", response_model=AIProviderRead)
def toggle_provider(
    provider_name: str,
    payload: AIProviderToggle,
    db: Session = Depends(get_db),
) -> AIProviderRead:
    row, meta = _get_provider_or_404(db, provider_name)
    if payload.active and not row.encrypted_api_key:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Ajoutez d'abord une clé API pour activer ce moteur IA.",
        )
    row.active = payload.active
    db.commit()
    db.refresh(row)
    return _serialize_provider(row, meta)


@router.post("/{provider_name}/test", response_model=AIProviderTestResponse)
def test_provider_connection(
    provider_name: str,
    db: Session = Depends(get_db),
) -> AIProviderTestResponse:
    """Decrypt the stored secret server-side and run a live connectivity check."""
    row, meta = _get_provider_or_404(db, provider_name)
    if not row.encrypted_api_key:
        return AIProviderTestResponse(
            provider_name=meta.provider_name,
            ok=False,
            status="missing_key",
            message=f"Aucune clé API enregistrée pour {meta.display_name}.",
        )

    try:
        plain = decrypt_secret(row.encrypted_api_key)
    except ValueError:
        return AIProviderTestResponse(
            provider_name=meta.provider_name,
            ok=False,
            status="decryption_error",
            message="Impossible de déchiffrer la clé stockée. Vérifiez ENCRYPTION_KEY et réenregistrez la clé.",
        )

    config = dict(row.configuration or {})
    selected_model = str(config.get("model") or meta.default_model)
    provider = build_translation_provider(
        provider_name=meta.provider_name,
        api_key=plain,
        model=selected_model,
    )
    result = provider.validate_connection()

    if result.ok:
        remote_models = provider.fetch_remote_models()
        if remote_models:
            config["cached_models"] = remote_models
            row.configuration = config
            db.commit()

    return AIProviderTestResponse(
        provider_name=result.provider_name,
        ok=result.ok,
        status=result.status,
        message=result.message,
        phase_notice=None,
    )


@router.post("/{provider_name}/refresh-models", response_model=AIProviderRead)
def refresh_provider_models(
    provider_name: str,
    db: Session = Depends(get_db),
) -> AIProviderRead:
    """Query the upstream provider API live to discover all models available to the saved key."""
    row, meta = _get_provider_or_404(db, provider_name)
    if not row.encrypted_api_key:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Enregistrez d'abord une clé API pour récupérer les modèles {meta.display_name}.",
        )
    try:
        plain = decrypt_secret(row.encrypted_api_key)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Impossible de déchiffrer la clé API stockée.",
        ) from exc

    config = dict(row.configuration or {})
    selected_model = str(config.get("model") or meta.default_model)
    provider = build_translation_provider(
        provider_name=meta.provider_name,
        api_key=plain,
        model=selected_model,
    )
    remote_models = provider.fetch_remote_models()
    config["cached_models"] = remote_models
    row.configuration = config
    db.commit()
    db.refresh(row)
    return _serialize_provider(row, meta)
