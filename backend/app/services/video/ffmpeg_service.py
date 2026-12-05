from __future__ import annotations

import fcntl
import json
import os
import shutil
import subprocess
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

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


def _try_mkvextract_subtitle_srt(
    video_path: Path,
    *,
    subtitle_index: int,
    timeout_seconds: int,
) -> bytes | None:
    """Fast-path MKV subtitle extraction via mkvmerge + mkvextract (2-3x faster on 30 GB+ MKVs)."""
    if video_path.suffix.lower() != ".mkv":
        return None
    if shutil.which("mkvmerge") is None or shutil.which("mkvextract") is None:
        return None

    try:
        probe = subprocess.run(
            ["mkvmerge", "-J", str(video_path)],
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
        if probe.returncode != 0:
            return None
        info = json.loads(probe.stdout or "{}")
        sub_tracks = [
            t for t in (info.get("tracks") or []) if t.get("type") == "subtitles"
        ]
        if subtitle_index < 0 or subtitle_index >= len(sub_tracks):
            return None
        target = sub_tracks[subtitle_index]
        codec_id = str((target.get("properties") or {}).get("codec_id") or "")
        # Only use direct mkvextract when the Matroska track is already SubRip/SRT text
        if codec_id not in {"S_TEXT/UTF8", "S_TEXT/ASCII"}:
            return None
        track_id = target.get("id")
        if track_id is None:
            return None
    except (FileNotFoundError, subprocess.TimeoutExpired, json.JSONDecodeError, ValueError):
        return None

    tmp_fd, tmp_path_str = tempfile.mkstemp(prefix="mkvsub_", suffix=".srt")
    os.close(tmp_fd)
    tmp_path = Path(tmp_path_str)
    try:
        proc = subprocess.run(
            ["mkvextract", "tracks", str(video_path), f"{track_id}:{tmp_path}"],
            capture_output=True,
            timeout=timeout_seconds,
            check=False,
        )
        if proc.returncode == 0 and tmp_path.exists() and tmp_path.stat().st_size > 0:
            return tmp_path.read_bytes()
    except (FileNotFoundError, subprocess.TimeoutExpired, OSError):
        return None
    finally:
        tmp_path.unlink(missing_ok=True)
    return None


def extract_embedded_subtitle_srt(
    video_path: Path,
    *,
    subtitle_index: int = 0,
    timeout_seconds: int = 900,
) -> bytes:
    """Extract an embedded subtitle stream directly into UTF-8 SRT bytes (mkvextract fast-path + FFmpeg fallback)."""
    fast_bytes = _try_mkvextract_subtitle_srt(
        video_path,
        subtitle_index=subtitle_index,
        timeout_seconds=timeout_seconds,
    )
    if fast_bytes and fast_bytes.strip():
        return fast_bytes

    cmd = [
        "ffmpeg",
        "-v",
        "error",
        "-i",
        str(video_path),
        "-vn",
        "-an",
        "-dn",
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

    # Never pre-warm monolithic playback.mp4 caches for huge files (>5 GB) or 10-bit HEVC (uses live streaming)
    settings = get_settings()
    try:
        if video_path.stat().st_size > settings.playback_cache_max_source_mb * 1024 * 1024:
            return False
    except OSError:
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
    purge_all_tmp: bool = False,
) -> int:
    """Keep at most `max_files` (default 5) playback.mp4 caches and purge any older than `ttl_hours` (default 48h).

    Also cleans up stale `playback.*.tmp.mp4` temp files (all on startup, or > 30 min old during runtime).
    Never touches original user videos or subtitle files — only generated `playback.mp4` caches.
    Returns the number of deleted cache/temp files.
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
        # Clean stale temporary remux files left behind by crashes/timeouts
        for tmp_file in root.glob("*/playback.*.tmp.mp4"):
            try:
                age = now - tmp_file.stat().st_mtime
                if purge_all_tmp or age > 1800:
                    tmp_file.unlink(missing_ok=True)
                    deleted += 1
            except OSError:
                pass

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


StreamingMode = Literal["direct", "cached", "live_transcode"]


@dataclass(frozen=True)
class MediaStreamInfo:
    video_codec: str | None
    video_pix_fmt: str | None
    audio_codec: str | None
    duration_ms: int
    file_size_bytes: int
    is_10bit: bool
    streaming_mode: StreamingMode


def probe_media_info(
    video_path: Path,
    timeout_seconds: int = 20,
) -> MediaStreamInfo:
    """Inspect video/audio codecs, 10-bit/HDR pixel format, duration, and optimal browser streaming mode."""
    try:
        file_size = video_path.stat().st_size if video_path.exists() else 0
    except OSError:
        file_size = 0

    cmd = [
        "ffprobe",
        "-v",
        "quiet",
        "-print_format",
        "json",
        "-show_format",
        "-show_streams",
        str(video_path),
    ]
    v_codec: str | None = None
    v_pix_fmt: str | None = None
    a_codec: str | None = None
    duration_ms = 0

    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=timeout_seconds,
            check=False,
        )
        if proc.returncode == 0:
            payload = json.loads(proc.stdout or "{}")
            streams = payload.get("streams") or []
            for s in streams:
                stype = s.get("codec_type")
                if stype == "video" and v_codec is None:
                    v_codec = str(s.get("codec_name") or "").lower() or None
                    v_pix_fmt = str(s.get("pix_fmt") or "").lower() or None
                elif stype == "audio" and a_codec is None:
                    a_codec = str(s.get("codec_name") or "").lower() or None
            fmt_dur = (payload.get("format") or {}).get("duration")
            if fmt_dur is not None:
                try:
                    duration_ms = max(0, int(float(fmt_dur) * 1000))
                except (TypeError, ValueError):
                    duration_ms = 0
    except (FileNotFoundError, subprocess.TimeoutExpired, json.JSONDecodeError):
        pass

    ext = video_path.suffix.lower()
    is_10bit = bool(v_pix_fmt and ("10" in v_pix_fmt or "12" in v_pix_fmt))
    needs_container_remux = ext in {".mkv"}
    needs_audio_transcode = a_codec is not None and a_codec not in BROWSER_AUDIO_CODECS
    # HEVC 10-bit (UHD HDR Blu-rays) frequently fail to decode in Chrome/Edge on Windows
    needs_video_transcode = bool(v_codec in {"hevc", "h265"} and is_10bit)

    settings = get_settings()
    max_cache_bytes = settings.playback_cache_max_source_mb * 1024 * 1024

    if not needs_container_remux and not needs_audio_transcode and not needs_video_transcode:
        mode: StreamingMode = "direct"
    elif file_size > max_cache_bytes or needs_video_transcode:
        mode = "live_transcode"
    else:
        mode = "cached"

    return MediaStreamInfo(
        video_codec=v_codec,
        video_pix_fmt=v_pix_fmt,
        audio_codec=a_codec,
        duration_ms=duration_ms,
        file_size_bytes=file_size,
        is_10bit=is_10bit,
        streaming_mode=mode,
    )


def build_live_stream_command(
    video_path: Path,
    info: MediaStreamInfo,
    *,
    start_seconds: float = 0.0,
) -> list[str]:
    """Build an FFmpeg command that outputs a browser-playable fragmented MP4 stream to stdout (0 bytes on disk)."""
    cmd: list[str] = ["ffmpeg", "-v", "error"]
    if start_seconds > 0.1:
        cmd.extend(["-ss", f"{start_seconds:.3f}"])

    cmd.extend(["-i", str(video_path), "-map", "0:v:0", "-map", "0:a:0?"])

    needs_video_transcode = bool(
        info.video_codec not in {"h264", "avc1"} or info.is_10bit
    )
    if needs_video_transcode:
        # Fast real-time 1080p 8-bit H.264 transcode so 4K HEVC 10-bit HDR plays smoothly in any browser
        cmd.extend(
            [
                "-vf",
                "scale=-2:'min(1080,ih)',format=yuv420p",
                "-c:v",
                "libx264",
                "-preset",
                "ultrafast",
                "-tune",
                "zerolatency",
                "-crf",
                "23",
                "-g",
                "48",
            ]
        )
    else:
        cmd.extend(["-c:v", "copy"])

    if info.audio_codec is not None and info.audio_codec not in BROWSER_AUDIO_CODECS:
        cmd.extend(["-c:a", "aac", "-ac", "2", "-b:a", "192k"])
    else:
        cmd.extend(["-c:a", "copy"])

    cmd.extend(
        [
            "-movflags",
            "frag_keyframe+empty_moov+default_base_moof",
            "-f",
            "mp4",
            "pipe:1",
        ]
    )
    return cmd


def probe_media_codecs(
    video_path: Path,
    timeout_seconds: int = 20,
) -> tuple[str | None, str | None]:
    """Return (video_codec, audio_codec) for the first video and audio streams."""
    info = probe_media_info(video_path, timeout_seconds=timeout_seconds)
    return info.video_codec, info.audio_codec


def ensure_browser_playable_media(
    video_path: Path,
    timeout_seconds: int = 300,
    cache_dir: Path | None = None,
) -> Path:
    """Return a browser-playable video path, fast-remuxing AC3/EAC3/DTS audio or MKV to MP4+AAC.

    Video frames are copied without re-encoding (`-c:v copy`), so even a 2 GB film
    converts its audio to stereo AAC in just a few seconds.
    Huge files (> playback_cache_max_source_mb) and 10-bit HEVC are NOT remuxed to disk —
    they are served via live fragmented MP4 streaming instead.
    """
    if not video_path.exists():
        return video_path

    target_dir = cache_dir if cache_dir is not None else video_path.parent
    target_dir.mkdir(parents=True, exist_ok=True)
    playback_path = target_dir / "playback.mp4"
    if playback_path.exists() and playback_path.stat().st_size > 0:
        _maybe_prune_on_hit(playback_path)
        return playback_path

    info = probe_media_info(video_path)
    if info.streaming_mode != "cached":
        return video_path

    v_codec = info.video_codec
    a_codec = info.audio_codec
    needs_audio_transcode = a_codec is not None and a_codec not in BROWSER_AUDIO_CODECS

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
