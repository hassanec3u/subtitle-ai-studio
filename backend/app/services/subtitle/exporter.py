from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Literal

from app.models import SubtitleEntry
from app.services.subtitle.parser import ms_to_srt_timecode

ExportFormat = Literal["srt", "vtt"]
ExportTrack = Literal["translated", "original", "bilingual"]

_SDH_PAREN_RE = re.compile(r"\([^)]*\)|\[[^\]]*\]")
_SDH_EMPTY_TAG_RE = re.compile(r"<(i|b|u)>\s*</\1>", re.IGNORECASE)
_SDH_MUSIC_ONLY_RE = re.compile(r"^[\s♪♫]+$")
_SDH_SPEAKER_RE = re.compile(
    r"^(\s*(?:-\s*)?(?:<i>\s*)?)(?:[A-ZÀ-ÖØ-Þ0-9][A-ZÀ-ÖØ-Þ0-9 '\-.#]{0,24})\s*:\s*"
)


def strip_sdh_text(text: str) -> str:
    """Remove hearing-impaired cues ((rires), [music], SPEAKER :, ♪♪) while keeping spoken dialogue."""
    if not text:
        return ""
    cleaned = _SDH_PAREN_RE.sub("", text)
    cleaned = _SDH_EMPTY_TAG_RE.sub("", cleaned)
    out_lines: list[str] = []
    for raw_line in cleaned.splitlines():
        line = _SDH_SPEAKER_RE.sub(r"\1", raw_line)
        line = _SDH_EMPTY_TAG_RE.sub("", line)
        line = re.sub(r"\s{2,}", " ", line).strip()
        if not line or line in ("-", "—", "–", ":") or _SDH_MUSIC_ONLY_RE.match(line):
            continue
        out_lines.append(line)
    return "\n".join(out_lines).strip()


@dataclass(frozen=True)
class ExportCheckItem:
    key: str
    label: str
    passed: bool
    severity: Literal["ok", "warning", "error"]
    detail: str


@dataclass
class ExportValidationReport:
    valid: bool
    can_export: bool
    format: ExportFormat
    track: ExportTrack
    total_cues: int
    exported_cues: int
    empty_cues: int
    untranslated_cues: int
    overlap_count: int
    out_of_order_count: int
    invalid_timing_count: int
    encoding: str = "UTF-8"
    checks: list[ExportCheckItem] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    preview: str = ""
    content: str = ""


def ms_to_vtt_timecode(ms: int) -> str:
    """Format integer milliseconds into canonical WebVTT HH:MM:SS.mmm."""
    return ms_to_srt_timecode(ms).replace(",", ".")


def _resolve_cue_text(
    entry: SubtitleEntry,
    track: ExportTrack,
    fallback_to_original: bool,
) -> tuple[str, bool]:
    """Return (text, was_missing_translation)."""
    orig = (entry.original_text or "").strip()
    trans = (entry.translated_text or "").strip()

    if track == "original":
        return orig, False
    if track == "bilingual":
        if trans and orig:
            return f"{orig}\n{trans}", False
        if trans:
            return trans, False
        return orig, True

    # track == "translated"
    if trans:
        return trans, False
    if fallback_to_original and orig:
        return orig, True
    return "", True


def validate_and_render_export(
    entries: list[SubtitleEntry],
    *,
    export_format: ExportFormat = "srt",
    track: ExportTrack = "translated",
    fallback_to_original: bool = True,
    strip_sdh: bool = False,
) -> ExportValidationReport:
    """Validate subtitle structure, sequence, timings, UTF-8, and chronological order, then render SRT/VTT."""
    ordered = sorted(entries, key=lambda e: e.sequence_number)
    total_cues = len(ordered)

    errors: list[str] = []
    warnings: list[str] = []

    if total_cues == 0:
        errors.append("Ce projet ne contient aucun sous-titre à exporter.")
        return ExportValidationReport(
            valid=False,
            can_export=False,
            format=export_format,
            track=track,
            total_cues=0,
            exported_cues=0,
            empty_cues=0,
            untranslated_cues=0,
            overlap_count=0,
            out_of_order_count=0,
            invalid_timing_count=0,
            checks=[
                ExportCheckItem(
                    key="structure",
                    label=f"Structure {export_format.upper()} valide",
                    passed=False,
                    severity="error",
                    detail="Aucun sous-titre présent dans le projet.",
                )
            ],
            errors=errors,
        )

    sequence_coherent = all(
        entry.sequence_number == idx for idx, entry in enumerate(ordered, start=1)
    )
    invalid_timing_count = 0
    out_of_order_count = 0
    overlap_count = 0
    empty_cues = 0
    untranslated_cues = 0

    rendered_blocks: list[str] = []
    # Ensure exported output strictly preserves chronological order
    chronological = sorted(ordered, key=lambda e: (e.start_time, e.end_time, e.sequence_number))

    for idx, entry in enumerate(ordered):
        if entry.start_time < 0 or entry.end_time < entry.start_time:
            invalid_timing_count += 1
        if idx > 0 and entry.start_time < ordered[idx - 1].start_time:
            out_of_order_count += 1
        if idx > 0 and entry.start_time < ordered[idx - 1].end_time:
            overlap_count += 1

    seq = 0
    for entry in chronological:
        cue_text, missing_trans = _resolve_cue_text(entry, track, fallback_to_original)
        if missing_trans:
            untranslated_cues += 1
        if strip_sdh:
            cue_text = strip_sdh_text(cue_text)
            if not cue_text:
                continue
        elif not cue_text:
            empty_cues += 1

        seq += 1
        if export_format == "vtt":
            timing = f"{ms_to_vtt_timecode(entry.start_time)} --> {ms_to_vtt_timecode(entry.end_time)}"
            rendered_blocks.append(f"{seq}\n{timing}\n{cue_text}")
        else:
            timing = f"{ms_to_srt_timecode(entry.start_time)} --> {ms_to_srt_timecode(entry.end_time)}"
            rendered_blocks.append(f"{seq}\n{timing}\n{cue_text}")

    if export_format == "vtt":
        content = "WEBVTT\n\n" + "\n\n".join(rendered_blocks) + "\n"
    else:
        content = "\n\n".join(rendered_blocks) + "\n"

    # Verify strict UTF-8 encodability
    utf8_ok = True
    try:
        content.encode("utf-8")
    except UnicodeEncodeError:
        utf8_ok = False
        errors.append("Erreur d'encodage UTF-8 détectée dans le contenu généré.")

    if invalid_timing_count > 0:
        errors.append(
            f"{invalid_timing_count} sous-titre(s) possède(nt) un timing invalide (fin antérieure au début)."
        )
    if out_of_order_count > 0:
        warnings.append(
            f"{out_of_order_count} inversion(s) chronologique(s) détectée(s) ; l'export les réordonne automatiquement."
        )
    if overlap_count > 0:
        warnings.append(
            f"{overlap_count} chevauchement(s) de timings détecté(s) entre sous-titres consécutifs."
        )
    if empty_cues > 0:
        warnings.append(
            f"{empty_cues} sous-titre(s) vide(s) dans la piste exportée."
        )
    if track == "translated" and untranslated_cues > 0 and fallback_to_original:
        warnings.append(
            f"{untranslated_cues} ligne(s) non traduite(s) utiliseront le texte source en secours."
        )

    checks: list[ExportCheckItem] = [
        ExportCheckItem(
            key="structure",
            label=f"Structure {export_format.upper()} valide",
            passed=total_cues > 0 and invalid_timing_count == 0,
            severity="ok" if invalid_timing_count == 0 else "error",
            detail=f"{total_cues} blocs {export_format.upper()} formatés.",
        ),
        ExportCheckItem(
            key="sequence",
            label="Numéros de séquence cohérents",
            passed=sequence_coherent,
            severity="ok" if sequence_coherent else "warning",
            detail=(
                f"Séquence continue 1 → {total_cues}."
                if sequence_coherent
                else f"Renumérotation automatique 1 → {total_cues} appliquée."
            ),
        ),
        ExportCheckItem(
            key="timings",
            label="Timestamps valides",
            passed=invalid_timing_count == 0,
            severity="ok" if invalid_timing_count == 0 else "error",
            detail=(
                "Tous les timestamps respectent début ≥ 0 et fin ≥ début."
                if invalid_timing_count == 0
                else f"{invalid_timing_count} timestamp(s) invalide(s)."
            ),
        ),
        ExportCheckItem(
            key="chronological",
            label="Ordre chronologique & chevauchements",
            passed=out_of_order_count == 0 and overlap_count == 0,
            severity="ok" if (out_of_order_count == 0 and overlap_count == 0) else "warning",
            detail=(
                "Ordre chronologique strict sans chevauchement."
                if (out_of_order_count == 0 and overlap_count == 0)
                else f"{out_of_order_count} désordre(s), {overlap_count} chevauchement(s)."
            ),
        ),
        ExportCheckItem(
            key="empty_cues",
            label="Aucun sous-titre vide involontaire",
            passed=empty_cues == 0,
            severity="ok" if empty_cues == 0 else "warning",
            detail=(
                "Toutes les lignes contiennent du texte."
                if empty_cues == 0
                else f"{empty_cues} ligne(s) vide(s) détectée(s)."
            ),
        ),
        ExportCheckItem(
            key="encoding",
            label="Encodage UTF-8",
            passed=utf8_ok,
            severity="ok" if utf8_ok else "error",
            detail="UTF-8 sans BOM validé." if utf8_ok else "Caractères non encodables en UTF-8.",
        ),
    ]

    preview_lines = content.splitlines()[:28]
    preview = "\n".join(preview_lines)
    if len(content.splitlines()) > 28:
        preview += "\n..."

    can_export = len(errors) == 0
    fully_valid = can_export and len(warnings) == 0

    return ExportValidationReport(
        valid=fully_valid,
        can_export=can_export,
        format=export_format,
        track=track,
        total_cues=total_cues,
        exported_cues=len(rendered_blocks),
        empty_cues=empty_cues,
        untranslated_cues=untranslated_cues,
        overlap_count=overlap_count,
        out_of_order_count=out_of_order_count,
        invalid_timing_count=invalid_timing_count,
        checks=checks,
        warnings=warnings,
        errors=errors,
        preview=preview,
        content=content,
    )
