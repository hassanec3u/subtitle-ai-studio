from __future__ import annotations

import re
import uuid

from fastapi import APIRouter, Depends, File, HTTPException, Query, Response, UploadFile, status
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.api.deps import get_db
from app.api.v1.projects import to_project_read
from app.api.v1.settings import get_or_create_settings
from app.core.config import get_settings
from app.models import (
    JobStatus,
    JobType,
    ProcessingJob,
    Project,
    ProjectStatus,
    ReviewStatus,
    SubtitleEntry,
)
from app.models.project import utcnow
from app.schemas import (
    SrtImportResponse,
    SubtitleEntryCreate,
    SubtitleEntryRead,
    SubtitleEntryUpdate,
    SubtitleListResponse,
    SubtitleReplaceRequest,
    SubtitleReplaceResponse,
    SubtitleStats,
    TimingShiftRequest,
    TimingShiftResponse,
)
from app.services.subtitle import (
    SrtParseError,
    ms_to_srt_timecode,
    parse_srt_bytes,
    save_project_upload,
    srt_timecode_to_ms,
)

router = APIRouter(prefix="/projects/{project_id}/subtitles", tags=["Subtitles"])


def _line_metrics(text: str, duration_ms: int) -> tuple[int, float]:
    if not text.strip():
        return 0, 0.0
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    max_len = max((len(line) for line in lines), default=0)
    total_chars = sum(len(line) for line in lines)
    cps = round(total_chars / (duration_ms / 1000.0), 1) if duration_ms > 0 else 0.0
    return max_len, cps


def _annotate_entries(
    entries: list[SubtitleEntry],
    max_chars_threshold: int,
) -> tuple[list[SubtitleEntryRead], SubtitleStats]:
    ordered = sorted(entries, key=lambda e: e.sequence_number)
    overlap_ids: set[uuid.UUID] = set()
    for idx in range(1, len(ordered)):
        prev = ordered[idx - 1]
        curr = ordered[idx]
        if curr.start_time < prev.end_time:
            overlap_ids.add(prev.id)
            overlap_ids.add(curr.id)

    annotated: list[SubtitleEntryRead] = []
    translated_cues = 0
    needs_review_cues = 0
    approved_cues = 0
    long_line_count = 0
    empty_original_count = 0
    overlap_pairs = 0

    for idx, entry in enumerate(ordered):
        if idx > 0 and entry.start_time < ordered[idx - 1].end_time:
            overlap_pairs += 1

        duration_ms = max(0, entry.end_time - entry.start_time)
        active_text = entry.translated_text.strip() or entry.original_text.strip()
        max_len, cps = _line_metrics(active_text, duration_ms)

        if entry.translated_text.strip():
            translated_cues += 1
        if entry.review_status == ReviewStatus.NEEDS_REVIEW:
            needs_review_cues += 1
        if entry.review_status == ReviewStatus.APPROVED:
            approved_cues += 1
        if max_len > max_chars_threshold:
            long_line_count += 1
        if not entry.original_text.strip():
            empty_original_count += 1

        annotated.append(
            SubtitleEntryRead(
                id=entry.id,
                project_id=entry.project_id,
                sequence_number=entry.sequence_number,
                start_time=entry.start_time,
                end_time=entry.end_time,
                start_timecode=ms_to_srt_timecode(entry.start_time),
                end_timecode=ms_to_srt_timecode(entry.end_time),
                duration_ms=duration_ms,
                original_text=entry.original_text,
                translated_text=entry.translated_text,
                review_status=entry.review_status,
                has_overlap=entry.id in overlap_ids,
                max_line_length=max_len,
                chars_per_second=cps,
            )
        )

    total_duration_ms = max((e.end_time for e in ordered), default=0)
    stats = SubtitleStats(
        total_cues=len(ordered),
        translated_cues=translated_cues,
        needs_review_cues=needs_review_cues,
        approved_cues=approved_cues,
        overlap_count=overlap_pairs,
        long_line_count=long_line_count,
        empty_original_count=empty_original_count,
        total_duration_ms=total_duration_ms,
        max_chars_threshold=max_chars_threshold,
    )
    return annotated, stats


def _get_project_or_404(db: Session, project_id: uuid.UUID) -> Project:
    project = db.get(Project, project_id)
    if project is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Projet introuvable.",
        )
    return project


@router.get("", response_model=SubtitleListResponse)
def list_project_subtitles(
    project_id: uuid.UUID,
    search: str | None = Query(default=None, max_length=120),
    review_status: ReviewStatus | None = Query(default=None),
    only_issues: bool = Query(default=False),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=5000, ge=1, le=20000),
    db: Session = Depends(get_db),
) -> SubtitleListResponse:
    project = _get_project_or_404(db, project_id)
    studio_settings = get_or_create_settings(db)
    max_chars = studio_settings.max_chars_per_line

    entries = list(
        db.scalars(
            select(SubtitleEntry)
            .where(SubtitleEntry.project_id == project_id)
            .order_by(SubtitleEntry.sequence_number.asc())
        ).all()
    )
    annotated, stats = _annotate_entries(entries, max_chars)

    filtered = annotated
    if review_status is not None:
        filtered = [item for item in filtered if item.review_status == review_status]
    if only_issues:
        filtered = [
            item
            for item in filtered
            if item.has_overlap
            or item.max_line_length > max_chars
            or not item.original_text.strip()
        ]
    if search and search.strip():
        needle = search.strip().lower()
        filtered = [
            item
            for item in filtered
            if needle in item.original_text.lower()
            or needle in item.translated_text.lower()
            or needle in str(item.sequence_number)
            or needle in item.start_timecode.lower()
        ]

    filtered_count = len(filtered)
    paged = filtered[offset : offset + limit]

    return SubtitleListResponse(
        project=to_project_read(db, project),
        stats=stats,
        items=paged,
        filtered_count=filtered_count,
    )


def _renumber_project_subtitles(db: Session, project_id: uuid.UUID) -> list[SubtitleEntry]:
    """Keep sequence_number strictly 1..N in chronological order without violating uq_subtitle_project_seq."""
    entries = list(
        db.scalars(
            select(SubtitleEntry)
            .where(SubtitleEntry.project_id == project_id)
            .order_by(
                SubtitleEntry.start_time.asc(),
                SubtitleEntry.end_time.asc(),
                SubtitleEntry.sequence_number.asc(),
            )
        ).all()
    )
    offset = len(entries) + 10000
    for idx, entry in enumerate(entries, start=1):
        entry.sequence_number = offset + idx
    db.flush()
    for idx, entry in enumerate(entries, start=1):
        entry.sequence_number = idx
    db.flush()
    return entries


@router.post("", response_model=SubtitleEntryRead, status_code=status.HTTP_201_CREATED)
def create_subtitle_entry(
    project_id: uuid.UUID,
    payload: SubtitleEntryCreate,
    db: Session = Depends(get_db),
) -> SubtitleEntryRead:
    """Create a new subtitle cue in chronological order and renumber sequence 1..N."""
    project = _get_project_or_404(db, project_id)

    try:
        if payload.start_timecode is not None:
            start_ms = srt_timecode_to_ms(payload.start_timecode)
        elif payload.start_time is not None:
            start_ms = payload.start_time
        else:
            start_ms = 0

        if payload.end_timecode is not None:
            end_ms = srt_timecode_to_ms(payload.end_timecode)
        elif payload.end_time is not None:
            end_ms = payload.end_time
        else:
            end_ms = start_ms + 2000
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc

    if start_ms < 0 or end_ms < start_ms:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Timestamps invalides : début ≥ 0 et fin ≥ début requis.",
        )

    existing_count = len(
        db.scalars(
            select(SubtitleEntry.id).where(SubtitleEntry.project_id == project_id)
        ).all()
    )
    translated = payload.translated_text.strip()
    review = payload.review_status or (
        ReviewStatus.DRAFT if translated else ReviewStatus.UNTRANSLATED
    )

    new_entry = SubtitleEntry(
        project_id=project_id,
        sequence_number=existing_count + 100000,
        start_time=start_ms,
        end_time=end_ms,
        original_text=payload.original_text.strip(),
        translated_text=translated,
        review_status=review,
    )
    db.add(new_entry)
    db.flush()

    ordered = _renumber_project_subtitles(db, project_id)
    project.updated_at = utcnow()
    db.commit()

    studio_settings = get_or_create_settings(db)
    annotated, _stats = _annotate_entries(ordered, studio_settings.max_chars_threshold if hasattr(studio_settings, "max_chars_threshold") else studio_settings.max_chars_per_line)
    for item in annotated:
        if item.id == new_entry.id:
            return item

    raise HTTPException(status_code=500, detail="Erreur interne après création du sous-titre.")


@router.delete(
    "/{entry_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
)
def delete_subtitle_entry(
    project_id: uuid.UUID,
    entry_id: uuid.UUID,
    db: Session = Depends(get_db),
) -> Response:
    """Delete a subtitle cue and renumber the remaining sequence 1..N."""
    project = _get_project_or_404(db, project_id)
    entry = db.scalar(
        select(SubtitleEntry).where(
            SubtitleEntry.id == entry_id,
            SubtitleEntry.project_id == project_id,
        )
    )
    if entry is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Sous-titre introuvable dans ce projet.",
        )

    db.delete(entry)
    db.flush()
    _renumber_project_subtitles(db, project_id)
    project.updated_at = utcnow()
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.patch("/{entry_id}", response_model=SubtitleEntryRead)
def update_subtitle_entry(
    project_id: uuid.UUID,
    entry_id: uuid.UUID,
    payload: SubtitleEntryUpdate,
    db: Session = Depends(get_db),
) -> SubtitleEntryRead:
    project = _get_project_or_404(db, project_id)
    entry = db.scalar(
        select(SubtitleEntry).where(
            SubtitleEntry.id == entry_id,
            SubtitleEntry.project_id == project_id,
        )
    )
    if entry is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Sous-titre introuvable dans ce projet.",
        )

    new_start = entry.start_time
    new_end = entry.end_time

    try:
        if payload.start_timecode is not None:
            new_start = srt_timecode_to_ms(payload.start_timecode)
        elif payload.start_time is not None:
            new_start = payload.start_time

        if payload.end_timecode is not None:
            new_end = srt_timecode_to_ms(payload.end_timecode)
        elif payload.end_time is not None:
            new_end = payload.end_time
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc

    if new_start < 0:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Le temps de début ne peut pas être négatif.",
        )
    if new_end < new_start:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=(
                f"Le temps de fin ({ms_to_srt_timecode(new_end)}) doit être "
                f"supérieur ou égal au début ({ms_to_srt_timecode(new_start)})."
            ),
        )

    entry.start_time = new_start
    entry.end_time = new_end

    if payload.original_text is not None:
        entry.original_text = payload.original_text.strip()

    if payload.translated_text is not None:
        entry.translated_text = payload.translated_text.strip()
        if payload.review_status is None:
            if entry.translated_text and entry.review_status == ReviewStatus.UNTRANSLATED:
                entry.review_status = ReviewStatus.DRAFT
            elif not entry.translated_text:
                entry.review_status = ReviewStatus.UNTRANSLATED

    if payload.review_status is not None:
        entry.review_status = payload.review_status

    project.updated_at = utcnow()
    db.commit()

    studio_settings = get_or_create_settings(db)
    all_entries = list(
        db.scalars(
            select(SubtitleEntry)
            .where(SubtitleEntry.project_id == project_id)
            .order_by(SubtitleEntry.sequence_number.asc())
        ).all()
    )
    annotated, _stats = _annotate_entries(all_entries, studio_settings.max_chars_per_line)
    for item in annotated:
        if item.id == entry_id:
            return item

    raise HTTPException(status_code=500, detail="Erreur interne de lecture du sous-titre.")


@router.post("/shift", response_model=TimingShiftResponse)
def shift_subtitles_timing(
    project_id: uuid.UUID,
    payload: TimingShiftRequest,
    db: Session = Depends(get_db),
) -> TimingShiftResponse:
    project = _get_project_or_404(db, project_id)
    if payload.offset_ms == 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Le décalage doit être différent de 0 ms.",
        )

    all_entries = list(
        db.scalars(
            select(SubtitleEntry)
            .where(SubtitleEntry.project_id == project_id)
            .order_by(SubtitleEntry.sequence_number.asc())
        ).all()
    )
    if not all_entries:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Ce projet ne contient aucun sous-titre à décaler.",
        )

    target_ids = set(payload.entry_ids) if payload.entry_ids else None
    targets: list[SubtitleEntry] = []
    for entry in all_entries:
        if target_ids is not None and entry.id not in target_ids:
            continue
        if payload.from_sequence is not None and entry.sequence_number < payload.from_sequence:
            continue
        if payload.to_sequence is not None and entry.sequence_number > payload.to_sequence:
            continue
        targets.append(entry)

    if not targets:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Aucun sous-titre ne correspond à la sélection demandée.",
        )

    min_start = min(entry.start_time for entry in targets)
    if min_start + payload.offset_ms < 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                f"Décalage impossible ({payload.offset_ms} ms) : le premier sous-titre ciblé "
                f"démarre à {ms_to_srt_timecode(min_start)} ({min_start} ms). "
                f"Décalage négatif maximal autorisé : -{min_start} ms."
            ),
        )

    for entry in targets:
        entry.start_time += payload.offset_ms
        entry.end_time += payload.offset_ms

    project.updated_at = utcnow()
    db.commit()

    studio_settings = get_or_create_settings(db)
    _annotated, stats = _annotate_entries(all_entries, studio_settings.max_chars_per_line)

    return TimingShiftResponse(
        updated_count=len(targets),
        offset_ms=payload.offset_ms,
        overlap_count=stats.overlap_count,
    )


@router.post("/replace", response_model=SubtitleReplaceResponse)
def replace_subtitles_text(
    project_id: uuid.UUID,
    payload: SubtitleReplaceRequest,
    db: Session = Depends(get_db),
) -> SubtitleReplaceResponse:
    """Atomically find and replace text across a project's subtitles."""
    project = _get_project_or_404(db, project_id)
    if payload.field not in ("translated_text", "original_text"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Le champ cible doit être 'translated_text' ou 'original_text'.",
        )

    stmt = (
        select(SubtitleEntry)
        .where(SubtitleEntry.project_id == project_id)
        .order_by(SubtitleEntry.sequence_number.asc())
    )
    if payload.entry_ids:
        stmt = stmt.where(SubtitleEntry.id.in_(payload.entry_ids))

    entries = list(db.scalars(stmt).all())
    flags = 0 if payload.case_sensitive else re.IGNORECASE
    pattern = re.compile(re.escape(payload.find_text), flags)

    updated_cues = 0
    total_replacements = 0

    for entry in entries:
        current = getattr(entry, payload.field) or ""
        new_value, count = pattern.subn(lambda _m: payload.replace_text, current)
        if count > 0:
            setattr(entry, payload.field, new_value)
            if payload.field == "translated_text" and entry.review_status == ReviewStatus.UNTRANSLATED and new_value.strip():
                entry.review_status = ReviewStatus.DRAFT
            updated_cues += 1
            total_replacements += count

    if updated_cues > 0:
        project.updated_at = utcnow()
        db.commit()

    return SubtitleReplaceResponse(
        updated_cues=updated_cues,
        total_replacements=total_replacements,
    )


@router.post("/import-srt", response_model=SrtImportResponse)
async def attach_manual_srt_to_project(
    project_id: uuid.UUID,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
) -> SrtImportResponse:
    """Attach or replace subtitles on an existing project (e.g., video with no embedded SRT)."""
    settings = get_settings()
    project = _get_project_or_404(db, project_id)

    original_filename = file.filename or "manual.srt"
    if not original_filename.lower().endswith(".srt"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Format non supporté. Seuls les fichiers .srt sont acceptés.",
        )

    max_bytes = settings.max_srt_size_mb * 1024 * 1024
    raw_bytes = await file.read(max_bytes + 1)
    if len(raw_bytes) > max_bytes:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"Le fichier SRT dépasse la limite maximale ({settings.max_srt_size_mb} Mo).",
        )

    try:
        parsed = parse_srt_bytes(raw_bytes)
    except SrtParseError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc

    save_project_upload(project.id, original_filename, raw_bytes)

    db.execute(delete(SubtitleEntry).where(SubtitleEntry.project_id == project.id))
    entries = [
        SubtitleEntry(
            project_id=project.id,
            sequence_number=cue.sequence_number,
            start_time=cue.start_time,
            end_time=cue.end_time,
            original_text=cue.text,
            translated_text="",
            review_status=ReviewStatus.UNTRANSLATED,
        )
        for cue in parsed.cues
    ]
    db.add_all(entries)

    job = ProcessingJob(
        project_id=project.id,
        job_type=JobType.SRT_PARSE,
        status=JobStatus.COMPLETED,
        progress=100,
    )
    db.add(job)

    if parsed.detected_language:
        project.source_language = parsed.detected_language
    project.status = ProjectStatus.PENDING
    project.updated_at = utcnow()
    db.commit()
    db.refresh(project)

    return SrtImportResponse(
        project=to_project_read(db, project),
        subtitle_count=len(parsed.cues),
        detected_language=parsed.detected_language,
        encoding_used=parsed.encoding_used,
        overlap_count=parsed.overlap_count,
        total_duration_ms=parsed.total_duration_ms,
        warnings=parsed.warnings,
    )
