from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.api.deps import get_db
from app.core.config import DEFAULT_SYSTEM_PROMPT
from app.models import AppSetting
from app.providers.catalog import PROVIDER_CATALOG
from app.schemas import AppSettingRead, AppSettingUpdate

router = APIRouter(prefix="/settings", tags=["Settings"])


def get_or_create_settings(db: Session) -> AppSetting:
    row = db.get(AppSetting, 1)
    if row is None:
        row = AppSetting(id=1, system_prompt=DEFAULT_SYSTEM_PROMPT)
        db.add(row)
        db.commit()
        db.refresh(row)
    return row


@router.get("", response_model=AppSettingRead)
def read_settings(db: Session = Depends(get_db)) -> AppSettingRead:
    row = get_or_create_settings(db)
    return AppSettingRead.model_validate(row)


@router.put("", response_model=AppSettingRead)
def update_settings(
    payload: AppSettingUpdate,
    db: Session = Depends(get_db),
) -> AppSettingRead:
    row = get_or_create_settings(db)
    update_data = payload.model_dump(exclude_unset=True)

    if "default_ai_provider" in update_data and update_data["default_ai_provider"] not in PROVIDER_CATALOG:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Moteur IA par défaut inconnu : '{update_data['default_ai_provider']}'.",
        )

    for key, value in update_data.items():
        if isinstance(value, str) and key != "system_prompt":
            value = value.strip()
        setattr(row, key, value)

    db.commit()
    db.refresh(row)
    return AppSettingRead.model_validate(row)


@router.post("/reset-prompt", response_model=AppSettingRead)
def reset_system_prompt(db: Session = Depends(get_db)) -> AppSettingRead:
    row = get_or_create_settings(db)
    row.system_prompt = DEFAULT_SYSTEM_PROMPT
    db.commit()
    db.refresh(row)
    return AppSettingRead.model_validate(row)
