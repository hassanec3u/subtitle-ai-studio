from __future__ import annotations

import fcntl
import json
import os
import subprocess
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

from app.core.config import get_settings


class VideoProcessingError(RuntimeError):
    """Raised when FFprobe or FFmpeg cannot inspect or extract subtitles from a video."""


class NoEmbeddedSubtitleError(VideoProcessingError):
    """Raised when a video file contains no extractable text subtitle track."""


TEXT_SUBTITLE_CODECS = {
    "subrip",
    "srt",
    "ass",
    "ssa",
    "webvtt",
    "mov_text",
    "text",
    "utf8",
}

ISO639_3_TO_2: dict[str, str] = {
    "eng": "en",
    "fre": "fr",
    "fra": "fr",
    "spa": "es",
    "ger": "de",
    "deu": "de",
    "ita": "it",
    "por": "pt",
    "jpn": "ja",
    "kor": "ko",
}


@dataclass(frozen=True)
class SubtitleTrackInfo:
    stream_index: int
    subtitle_index: int
    codec_name: str
    language: str | None
    title: str | None
    is_text_based: bool
    is_default: bool


def _normalize_lang(raw: str | None) -> str | None:
    if not raw:
        return None
    cleaned = raw.strip().lower()
    if cleaned in ("und", "unknown", ""):
        return None
    return ISO639_3_TO_2.get(cleaned, cleaned[:2] if len(cleaned) >= 2 else cleaned)


def probe_video_subtitles(
    video_path: Path,
    timeout_seconds: int = 30,
) -> list[SubtitleTrackInfo]:
    """Inspect all embedded subtitle tracks inside a video container using ffprobe."""
    if not video_path.exists():
        raise VideoProcessingError("Le fichier vidéo source est introuvable sur le disque.")

    cmd = [
        "ffprobe",
        "-v",
        "quiet",
        "-print_format",
        "json",
        "-select_streams",
        "s",
        "-show_streams",
        str(video_path),
    ]
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=timeout_seconds,
            check=False,
        )
    except FileNotFoundError as exc:
        raise VideoProcessingError("FFprobe n'est pas installé dans l'environnement serveur.") from exc
    except subprocess.TimeoutExpired as exc:
        raise VideoProcessingError("L'analyse de la vidéo (ffprobe) a expiré.") from exc

    if proc.returncode != 0:
        raise VideoProcessingError(
            "Impossible de lire les pistes de cette vidéo. Vérifiez que le fichier n'est pas corrompu."
        )

    try:
        payload = json.loads(proc.stdout or "{}")
    except json.JSONDecodeError as exc:
        raise VideoProcessingError("Sortie ffprobe invalide.") from exc

    streams = payload.get("streams") or []
    tracks: list[SubtitleTrackInfo] = []

    for sub_idx, stream in enumerate(streams):
        codec = str(stream.get("codec_name") or "unknown").lower()
        tags = stream.get("tags") or {}
        disposition = stream.get("disposition") or {}
        tracks.append(
            SubtitleTrackInfo(
                stream_index=int(stream.get("index", sub_idx)),
                subtitle_index=sub_idx,
                codec_name=codec,
                language=_normalize_lang(tags.get("language") or tags.get("LANGUAGE")),
                title=(tags.get("title") or tags.get("TITLE") or None),
                is_text_based=codec in TEXT_SUBTITLE_CODECS,
                is_default=bool(disposition.get("default", 0)),
            )
        )

    return tracks


def select_best_subtitle_track(
    tracks: list[SubtitleTrackInfo],
    *,
    preferred_language: str | None = None,
    explicit_subtitle_index: int | None = None,
) -> SubtitleTrackInfo:
    """Pick the requested or best embedded text subtitle track, or raise if none exists."""
    if not tracks:
        raise NoEmbeddedSubtitleError(
            "Aucune piste de sous-titres n'est intégrée dans cette vidéo. "
            "Aucune action n'a été effectuée."
        )

    text_tracks = [t for t in tracks if t.is_text_based]
    if not text_tracks:
        codecs = ", ".join(sorted({t.codec_name for t in tracks}))
        raise NoEmbeddedSubtitleError(
            f"Cette vidéo ne contient que des sous-titres image ({codecs}) non extractibles en texte SRT. "
            "Aucune action n'a été effectuée."
        )

    if explicit_subtitle_index is not None:
        match = next(
            (t for t in text_tracks if t.subtitle_index == explicit_subtitle_index),
            None,
        )
        if match is None:
            raise NoEmbeddedSubtitleError(
                f"La piste de sous-titres #{explicit_subtitle_index} est introuvable ou n'est pas au format texte."
            )
        return match

    pref = _normalize_lang(preferred_language)
    if pref and pref != "auto":
        lang_matches = [t for t in text_tracks if t.language == pref]
        if lang_matches:
            default_match = next((t for t in lang_matches if t.is_default), None)
            return default_match or lang_matches[0]

    default_track = next((t for t in text_tracks if t.is_default), None)
    return default_track or text_tracks[0]


def extract_embedded_subtitle_srt(
    video_path: Path,
    *,
    subtitle_index: int = 0,
    timeout_seconds: int = 120,
) -> bytes:
    """Extract an embedded subtitle stream directly into UTF-8 SRT bytes via FFmpeg."""
    cmd = [
        "ffmpeg",
        "-v",
        "error",
        "-i",
        str(video_path),
        "-map",
        f"0:s:{subtitle_index}",
        "-f",
        "srt",
        "pipe:1",
    ]
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            timeout=timeout_seconds,
            check=False,
        )
    except FileNotFoundError as exc:
        raise VideoProcessingError("FFmpeg n'est pas installé dans l'environnement serveur.") from exc
    except subprocess.TimeoutExpired as exc:
        raise VideoProcessingError("L'extraction du sous-titre FFmpeg a expiré.") from exc

    if proc.returncode != 0 or not proc.stdout.strip():
        err_text = (proc.stderr or b"").decode("utf-8", errors="ignore").strip()
        raise VideoProcessingError(
            f"Impossible d'extraire la piste de sous-titres #{subtitle_index} en SRT"
            + (f" : {err_text[:200]}" if err_text else ".")
        )

    return proc.stdout


BROWSER_AUDIO_CODECS = {"aac", "mp3", "opus", "vorbis", "flac"}
_REMUX_LOCKS: dict[str, threading.Lock] = {}
_REMUX_LOCKS_GUARD = threading.Lock()
_LAST_PRUNE_TS: float = 0.0
_PRUNE_LOCK = threading.Lock()
_PREWARM_IN_FLIGHT: set[str] = set()
_PREWARM_LOCK = threading.Lock()
_PREWARM_EXECUTOR = ThreadPoolExecutor(max_workers=1, thread_name_prefix="playback-prewarm")


def schedule_playback_prewarm(
    video_path: Path | None,
    *,
    cache_dir: Path | None = None,
    delay_seconds: float = 0.0,
) -> bool:
    """Queue a single non-blocking background remux (AC3/MKV -> playback.mp4) if not already cached.

    Uses a single-worker pool so at most one background FFmpeg remux runs at a time,
    keeping CPU/disk completely smooth while the user watches the current episode.
    Returns True if a new pre-warm job was scheduled, False if skipped/already cached.
    """
    if video_path is None or not video_path.exists():
        return False

    target_dir = cache_dir if cache_dir is not None else video_path.parent
    playback_path = target_dir / "playback.mp4"
    if playback_path.exists() and playback_path.stat().st_size > 0:
        return False

    key = str(target_dir.resolve())
    with _PREWARM_LOCK:
        if key in _PREWARM_IN_FLIGHT:
            return False
        _PREWARM_IN_FLIGHT.add(key)

    def _run() -> None:
        try:
            if delay_seconds > 0:
                time.sleep(delay_seconds)
            if playback_path.exists() and playback_path.stat().st_size > 0:
                return
            ensure_browser_playable_media(video_path, cache_dir=cache_dir)
        except Exception:
            pass
        finally:
            with _PREWARM_LOCK:
                _PREWARM_IN_FLIGHT.discard(key)

    _PREWARM_EXECUTOR.submit(_run)
    return True


def prune_playback_cache(
    uploads_root: Path | None = None,
    *,
    keep_path: Path | None = None,
    max_files: int | None = None,
    ttl_hours: int | None = None,
) -> int:
    """Keep at most `max_files` (default 5) playback.mp4 caches and purge any older than `ttl_hours` (default 48h).

    Never touches original user videos or subtitle files — only generated `playback.mp4` caches.
    Returns the number of deleted `playback.mp4` cache files.
    """
    settings = get_settings()
    root = uploads_root if uploads_root is not None else (settings.storage_root / "uploads")
    limit = max_files if max_files is not None else settings.playback_cache_max_files
    ttl_sec = (ttl_hours if ttl_hours is not None else settings.playback_cache_ttl_hours) * 3600

    if not root.exists():
        return 0

    keep_resolved = keep_path.resolve() if keep_path is not None else None
    now = time.time()
    deleted = 0

    with _PRUNE_LOCK:
        candidates: list[tuple[float, Path]] = []
        for cache_file in root.glob("*/playback.mp4"):
            try:
                resolved = cache_file.resolve()
                st = cache_file.stat()
            except OSError:
                continue

            if keep_resolved is not None and resolved == keep_resolved:
                candidates.append((now, cache_file))
                continue

            # Rule 1: purge caches older than TTL (48h)
            if ttl_sec > 0 and (now - st.st_mtime) > ttl_sec:
                try:
                    cache_file.unlink(missing_ok=True)
                    deleted += 1
                except OSError:
                    pass
                continue

            candidates.append((st.st_mtime, cache_file))

        # Rule 2: keep only the `limit` (5) most recently used/created playback caches
        if limit >= 0 and len(candidates) > limit:
            candidates.sort(key=lambda item: item[0], reverse=True)
            for _mtime, stale_file in candidates[limit:]:
                try:
                    if keep_resolved is not None and stale_file.resolve() == keep_resolved:
                        continue
                    stale_file.unlink(missing_ok=True)
                    deleted += 1
                except OSError:
                    pass

    return deleted


def _maybe_prune_on_hit(playback_path: Path) -> None:
    global _LAST_PRUNE_TS
    now = time.time()
    try:
        st = playback_path.stat()
        if (now - st.st_mtime) > 60:
            os.utime(playback_path, (now, now))
    except OSError:
        pass
    if (now - _LAST_PRUNE_TS) > 60:
        _LAST_PRUNE_TS = now
        prune_playback_cache(keep_path=playback_path)


def _get_remux_lock(key: str) -> threading.Lock:
    with _REMUX_LOCKS_GUARD:
        lock = _REMUX_LOCKS.get(key)
        if lock is None:
            lock = threading.Lock()
            _REMUX_LOCKS[key] = lock
        return lock


def probe_media_codecs(
    video_path: Path,
    timeout_seconds: int = 20,
) -> tuple[str | None, str | None]:
    """Return (video_codec, audio_codec) for the first video and audio streams."""
    cmd = [
        "ffprobe",
        "-v",
        "quiet",
        "-print_format",
        "json",
        "-show_streams",
        str(video_path),
    ]
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=timeout_seconds,
            check=False,
        )
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return None, None

    if proc.returncode != 0:
        return None, None

    try:
        streams = json.loads(proc.stdout or "{}").get("streams") or []
    except json.JSONDecodeError:
        return None, None

    v_codec = next(
        (str(s.get("codec_name", "")).lower() for s in streams if s.get("codec_type") == "video"),
        None,
    )
    a_codec = next(
        (str(s.get("codec_name", "")).lower() for s in streams if s.get("codec_type") == "audio"),
        None,
    )
    return v_codec, a_codec


def ensure_browser_playable_media(
    video_path: Path,
    timeout_seconds: int = 300,
    cache_dir: Path | None = None,
) -> Path:
    """Return a browser-playable video path, fast-remuxing AC3/EAC3/DTS audio or MKV to MP4+AAC.

    Video frames are copied without re-encoding (`-c:v copy`), so even a 2 GB film
    converts its audio to stereo AAC in just a few seconds.
    """
    if not video_path.exists():
        return video_path

    target_dir = cache_dir if cache_dir is not None else video_path.parent
    target_dir.mkdir(parents=True, exist_ok=True)
    playback_path = target_dir / "playback.mp4"
    if playback_path.exists() and playback_path.stat().st_size > 0:
        _maybe_prune_on_hit(playback_path)
        return playback_path

    v_codec, a_codec = probe_media_codecs(video_path)
    ext = video_path.suffix.lower()

    needs_container_remux = ext in {".mkv"}
    needs_audio_transcode = a_codec is not None and a_codec not in BROWSER_AUDIO_CODECS

    if not needs_container_remux and not needs_audio_transcode:
        return video_path

    lock = _get_remux_lock(str(target_dir))
    lock_file_path = target_dir / ".playback.lock"
    with lock, lock_file_path.open("w") as lf:
        fcntl.flock(lf.fileno(), fcntl.LOCK_EX)
        try:
            if playback_path.exists() and playback_path.stat().st_size > 0:
                return playback_path

            tmp_output = target_dir / f"playback.{os.getpid()}.tmp.mp4"
            cmd = [
                "ffmpeg",
                "-y",
                "-v",
                "error",
                "-i",
                str(video_path),
                "-map",
                "0:v:0",
                "-map",
                "0:a:0?",
                "-c:v",
                "copy",
            ]
            if v_codec in {"hevc", "h265"}:
                cmd.extend(["-tag:v", "hvc1"])

            if needs_audio_transcode:
                cmd.extend(["-c:a", "aac", "-ac", "2", "-b:a", "192k"])
            else:
                cmd.extend(["-c:a", "copy"])

            cmd.extend(["-movflags", "+faststart", str(tmp_output)])

            try:
                proc = subprocess.run(
                    cmd,
                    capture_output=True,
                    timeout=timeout_seconds,
                    check=False,
                )
                if proc.returncode == 0 and tmp_output.exists() and tmp_output.stat().st_size > 0:
                    tmp_output.replace(playback_path)
                    prune_playback_cache(keep_path=playback_path)
                    return playback_path
            except (FileNotFoundError, subprocess.TimeoutExpired):
                pass
            finally:
                tmp_output.unlink(missing_ok=True)
        finally:
            fcntl.flock(lf.fileno(), fcntl.LOCK_UN)

    return video_path


ISO639_2_FROM_1: dict[str, str] = {
    "fr": "fre",
    "en": "eng",
    "es": "spa",
    "de": "ger",
    "it": "ita",
    "pt": "por",
    "ja": "jpn",
    "ko": "kor",
}


def _to_iso639_2(lang: str | None) -> str:
    if not lang:
        return "und"
    cleaned = lang.strip().lower()
    if len(cleaned) == 3:
        return cleaned
    return ISO639_2_FROM_1.get(cleaned[:2], "und")


def mux_soft_subtitles(
    *,
    video_path: Path,
    primary_srt_path: Path,
    output_path: Path,
    container: str = "mkv",
    primary_language: str = "fr",
    primary_title: str = "Français",
    secondary_srt_path: Path | None = None,
    secondary_language: str | None = None,
    secondary_title: str | None = None,
    keep_existing_subtitles: bool = False,
    timeout_seconds: int = 240,
) -> Path:
    """Instant lossless soft-sub remux (-c:v copy -c:a copy) embedding SRT tracks into MKV or MP4."""
    if not video_path.exists():
        raise VideoProcessingError("La vidéo source est introuvable sur le serveur.")
    if not primary_srt_path.exists():
        raise VideoProcessingError("Le fichier SRT à intégrer est introuvable.")

    fmt = container.strip().lower()
    if fmt not in ("mkv", "mp4"):
        raise VideoProcessingError(f"Format conteneur non supporté : '{container}'.")

    sub_codec = "srt" if fmt == "mkv" else "mov_text"
    output_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_output = output_path.parent / f"{output_path.stem}.{os.getpid()}.tmp.{fmt}"

    def _build_cmd(transcode_audio_for_mp4: bool = False) -> list[str]:
        cmd = [
            "ffmpeg",
            "-y",
            "-v",
            "error",
            "-i",
            str(video_path),
            "-sub_charenc",
            "UTF-8",
            "-i",
            str(primary_srt_path),
        ]
        if secondary_srt_path is not None:
            cmd.extend(["-sub_charenc", "UTF-8", "-i", str(secondary_srt_path)])

        cmd.extend(["-map", "0:v:0", "-map", "0:a?", "-map", "1:0"])
        if secondary_srt_path is not None:
            cmd.extend(["-map", "2:0"])
        if keep_existing_subtitles:
            cmd.extend(["-map", "0:s?"])

        cmd.extend(["-c:v", "copy"])
        if transcode_audio_for_mp4:
            cmd.extend(["-c:a", "aac", "-ac", "2", "-b:a", "192k"])
        else:
            cmd.extend(["-c:a", "copy"])

        cmd.extend(["-c:s", sub_codec])

        primary_iso = _to_iso639_2(primary_language)
        cmd.extend(
            [
                "-metadata:s:s:0",
                f"language={primary_iso}",
                "-metadata:s:s:0",
                f"title={primary_title}",
                "-disposition:s:0",
                "default",
            ]
        )

        if secondary_srt_path is not None:
            sec_iso = _to_iso639_2(secondary_language)
            cmd.extend(
                [
                    "-metadata:s:s:1",
                    f"language={sec_iso}",
                    "-metadata:s:s:1",
                    f"title={secondary_title or 'Original'}",
                    "-disposition:s:1",
                    "0",
                ]
            )

        if fmt == "mp4":
            cmd.extend(["-movflags", "+faststart"])

        cmd.append(str(tmp_output))
        return cmd

    try:
        proc = subprocess.run(
            _build_cmd(transcode_audio_for_mp4=False),
            capture_output=True,
            text=True,
            timeout=timeout_seconds,
            check=False,
        )
        if proc.returncode != 0 and fmt == "mp4":
            tmp_output.unlink(missing_ok=True)
            proc = subprocess.run(
                _build_cmd(transcode_audio_for_mp4=True),
                capture_output=True,
                text=True,
                timeout=timeout_seconds,
                check=False,
            )

        if proc.returncode != 0 or not tmp_output.exists() or tmp_output.stat().st_size == 0:
            err_detail = (proc.stderr or "").strip()[:300]
            raise VideoProcessingError(
                f"Échec du remuxage FFmpeg en {fmt.upper()}"
                + (f" : {err_detail}" if err_detail else ".")
            )

        tmp_output.replace(output_path)
        return output_path
    except FileNotFoundError as exc:
        raise VideoProcessingError("FFmpeg n'est pas installé dans l'environnement serveur.") from exc
    except subprocess.TimeoutExpired as exc:
        raise VideoProcessingError("Le remuxage vidéo FFmpeg a expiré.") from exc
    finally:
        tmp_output.unlink(missing_ok=True)
