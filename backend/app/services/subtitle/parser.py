from __future__ import annotations

import re
from dataclasses import dataclass, field


TIMECODE_PATTERN = re.compile(
    r"^(?P<sh>\d{1,2}):(?P<sm>\d{2}):(?P<ss>\d{2})[,.](?P<sms>\d{1,3})\s*-->\s*"
    r"(?P<eh>\d{1,2}):(?P<em_>\d{2}):(?P<es>\d{2})[,.](?P<ems>\d{1,3})"
)

SINGLE_TIMECODE_PATTERN = re.compile(
    r"^(?P<h>\d{1,2}):(?P<m>\d{2}):(?P<s>\d{2})[,.](?P<ms>\d{1,3})$"
)

CONTROL_CHARS_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


@dataclass(frozen=True)
class ParsedCue:
    sequence_number: int
    start_time: int
    end_time: int
    text: str


@dataclass
class SrtParseResult:
    cues: list[ParsedCue] = field(default_factory=list)
    detected_language: str = "en"
    warnings: list[str] = field(default_factory=list)
    overlap_count: int = 0
    empty_cue_count: int = 0
    total_duration_ms: int = 0
    encoding_used: str = "utf-8"


class SrtParseError(ValueError):
    """Raised when an uploaded SRT file cannot be parsed into valid cues."""


def _pad_ms(raw_ms: str) -> int:
    return int(raw_ms.ljust(3, "0")[:3])


def srt_timecode_to_ms(value: str) -> int:
    """Parse HH:MM:SS,mmm (or HH:MM:SS.mmm) into integer milliseconds."""
    match = SINGLE_TIMECODE_PATTERN.match(value.strip())
    if not match:
        raise ValueError(f"Format de timecode invalide : '{value}'. Attendu : HH:MM:SS,mmm")
    hours = int(match.group("h"))
    minutes = int(match.group("m"))
    seconds = int(match.group("s"))
    millis = _pad_ms(match.group("ms"))
    if minutes >= 60 or seconds >= 60:
        raise ValueError(f"Minutes ou secondes hors limites dans le timecode : '{value}'")
    return ((hours * 3600) + (minutes * 60) + seconds) * 1000 + millis


def ms_to_srt_timecode(ms: int) -> str:
    """Format integer milliseconds into canonical SRT HH:MM:SS,mmm."""
    clamped = max(0, int(ms))
    hours, rem = divmod(clamped, 3_600_000)
    minutes, rem = divmod(rem, 60_000)
    seconds, millis = divmod(rem, 1_000)
    return f"{hours:02d}:{minutes:02d}:{seconds:02d},{millis:03d}"


def decode_srt_bytes(raw_bytes: bytes) -> tuple[str, str]:
    """Decode raw SRT bytes cleanly, preferring UTF-8 (with or without BOM)."""
    if not raw_bytes:
        raise SrtParseError("Le fichier SRT est vide.")

    for encoding in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
        try:
            text = raw_bytes.decode(encoding)
            return text, encoding
        except UnicodeDecodeError:
            continue
    raise SrtParseError("Impossible de décoder le fichier SRT en UTF-8 ou Latin-1.")


def detect_language_from_cues(cues: list[ParsedCue]) -> str:
    """Lightweight deterministic language detector over subtitle dialogue."""
    sample = " ".join(c.text for c in cues[:40]).lower()
    padded = f" {re.sub(r'[^a-zà-öø-ÿ]+', ' ', sample)} "

    stop_words: dict[str, tuple[str, ...]] = {
        "en": ("the", "and", "you", "that", "what", "have", "this", "not", "are", "with", "for", "don", "it"),
        "fr": ("les", "des", "est", "pas", "que", "vous", "nous", "dans", "pour", "avec", "une", "mais", "sur"),
        "es": ("los", "las", "que", "por", "para", "con", "una", "como", "pero", "estoy", "más", "todo"),
        "de": ("der", "die", "das", "und", "nicht", "ich", "ist", "sie", "wir", "mit", "ein", "auf"),
        "it": ("che", "non", "per", "una", "sono", "con", "gli", "della", "questo", "come", "tutto"),
        "pt": ("que", "não", "para", "uma", "com", "você", "isso", "como", "mais", "está", "por"),
    }

    best_lang = "en"
    best_score = 0
    for lang, words in stop_words.items():
        score = sum(padded.count(f" {word} ") for word in words)
        if score > best_score:
            best_score = score
            best_lang = lang

    return best_lang


def parse_srt_bytes(raw_bytes: bytes) -> SrtParseResult:
    """Parse, sanitize, and validate a raw SRT file payload."""
    decoded, encoding_used = decode_srt_bytes(raw_bytes)
    normalized = decoded.replace("\r\n", "\n").replace("\r", "\n")
    normalized = CONTROL_CHARS_RE.sub("", normalized).strip()

    if not normalized:
        raise SrtParseError("Le fichier SRT ne contient aucun texte exploitable.")

    raw_blocks = re.split(r"\n{2,}", normalized)
    parsed: list[tuple[int, int, int, str]] = []
    warnings: list[str] = []
    empty_cues = 0
    invalid_blocks = 0

    for block_idx, block in enumerate(raw_blocks, start=1):
        lines = [line.strip() for line in block.split("\n") if line.strip() != ""]
        if not lines:
            continue

        timing_line_idx = -1
        for idx, candidate in enumerate(lines[:2]):
            if TIMECODE_PATTERN.match(candidate):
                timing_line_idx = idx
                break

        if timing_line_idx == -1:
            invalid_blocks += 1
            if len(warnings) < 10:
                warnings.append(f"Bloc #{block_idx} ignoré : aucun timestamp SRT valide trouvé.")
            continue

        match = TIMECODE_PATTERN.match(lines[timing_line_idx])
        assert match is not None

        sh, sm, ss, sms = (
            int(match.group("sh")),
            int(match.group("sm")),
            int(match.group("ss")),
            _pad_ms(match.group("sms")),
        )
        eh, em_, es, ems = (
            int(match.group("eh")),
            int(match.group("em_")),
            int(match.group("es")),
            _pad_ms(match.group("ems")),
        )

        if sm >= 60 or ss >= 60 or em_ >= 60 or es >= 60:
            invalid_blocks += 1
            if len(warnings) < 10:
                warnings.append(f"Bloc #{block_idx} ignoré : minutes/secondes invalides dans le timecode.")
            continue

        start_ms = ((sh * 3600) + (sm * 60) + ss) * 1000 + sms
        end_ms = ((eh * 3600) + (em_ * 60) + es) * 1000 + ems

        if end_ms < start_ms:
            invalid_blocks += 1
            if len(warnings) < 10:
                warnings.append(
                    f"Bloc #{block_idx} ignoré : timestamp de fin ({ms_to_srt_timecode(end_ms)}) "
                    f"antérieur au début ({ms_to_srt_timecode(start_ms)})."
                )
            continue

        cue_text = "\n".join(lines[timing_line_idx + 1 :]).strip()
        if not cue_text:
            empty_cues += 1
            cue_text = ""

        parsed.append((block_idx, start_ms, end_ms, cue_text))

    if not parsed:
        raise SrtParseError(
            "Aucun sous-titre valide n'a pu être extrait de ce fichier SRT. "
            "Vérifiez que la structure respecte le format standard (HH:MM:SS,mmm --> HH:MM:SS,mmm)."
        )

    # Check chronological order before normalizing sequence numbers
    out_of_order = any(
        parsed[i][1] < parsed[i - 1][1] for i in range(1, len(parsed))
    )
    if out_of_order:
        warnings.append(
            "Certains sous-titres n'étaient pas dans l'ordre chronologique ; ils ont été réordonnés automatiquement."
        )
        parsed.sort(key=lambda item: (item[1], item[2], item[0]))

    cues: list[ParsedCue] = []
    overlap_count = 0
    for seq, (_orig_idx, start_ms, end_ms, cue_text) in enumerate(parsed, start=1):
        if cues and start_ms < cues[-1].end_time:
            overlap_count += 1
        cues.append(
            ParsedCue(
                sequence_number=seq,
                start_time=start_ms,
                end_time=end_ms,
                text=cue_text,
            )
        )

    if overlap_count > 0:
        warnings.append(
            f"{overlap_count} chevauchement(s) de timings détecté(s) entre des sous-titres consécutifs."
        )
    if empty_cues > 0:
        warnings.append(f"{empty_cues} sous-titre(s) sans texte détecté(s).")
    if invalid_blocks > 0:
        warnings.append(f"{invalid_blocks} bloc(s) malformé(s) ignoré(s) lors de l'import.")

    total_duration_ms = max(c.end_time for c in cues) if cues else 0

    return SrtParseResult(
        cues=cues,
        detected_language=detect_language_from_cues(cues),
        warnings=warnings,
        overlap_count=overlap_count,
        empty_cue_count=empty_cues,
        total_duration_ms=total_duration_ms,
        encoding_used=encoding_used,
    )
