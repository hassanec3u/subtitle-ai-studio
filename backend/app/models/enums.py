from __future__ import annotations

import enum


class ProjectSourceType(str, enum.Enum):
    SRT = "srt"
    VIDEO = "video"


class ProjectStatus(str, enum.Enum):
    PENDING = "pending"
    PROCESSING = "processing"
    COMPLETED = "completed"
    ERROR = "error"


class ReviewStatus(str, enum.Enum):
    UNTRANSLATED = "untranslated"
    DRAFT = "draft"
    NEEDS_REVIEW = "needs_review"
    APPROVED = "approved"


class JobType(str, enum.Enum):
    SRT_PARSE = "srt_parse"
    AUDIO_EXTRACT = "audio_extract"
    TRANSCRIPTION = "transcription"
    TRANSLATION = "translation"
    EXPORT = "export"


class JobStatus(str, enum.Enum):
    QUEUED = "queued"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


class TranslationStyle(str, enum.Enum):
    NATURAL = "natural"
    FAITHFUL = "faithful"
    CINEMATIC = "cinematic"


class TranslationRegister(str, enum.Enum):
    CASUAL = "casual"
    NEUTRAL = "neutral"
    FORMAL = "formal"
