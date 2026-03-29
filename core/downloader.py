"""
core/downloader.py
------------------
yt-dlp wrapper: format fetching, threaded downloads, playlist support,
progress hooks, cancellation, and download history logging.
"""

import os
import threading
import logging
import sqlite3
import json
from datetime import datetime
from pathlib import Path
from typing import Callable, Optional

import yt_dlp

from utils.helpers import get_default_download_dir, sanitize_filename
from core.converter import find_ffmpeg

logger = logging.getLogger("video_downloader.downloader")

# ─────────────────────────────────────────────
#  History DB
# ─────────────────────────────────────────────

DB_PATH = Path.home() / ".video_downloader" / "history.db"


def _init_db():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS history (
            id        INTEGER PRIMARY KEY AUTOINCREMENT,
            title     TEXT,
            url       TEXT,
            filepath  TEXT,
            size      INTEGER,
            duration  INTEGER,
            thumbnail TEXT,
            platform  TEXT,
            added_at  TEXT
        )
        """
    )
    conn.commit()
    conn.close()


def add_history(title, url, filepath, size=None, duration=None, thumbnail=None, platform=None):
    _init_db()
    conn = sqlite3.connect(DB_PATH)
    conn.execute(
        "INSERT INTO history (title, url, filepath, size, duration, thumbnail, platform, added_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (title, url, filepath, size, duration, thumbnail, platform, datetime.now().isoformat()),
    )
    conn.commit()
    conn.close()


def get_history():
    _init_db()
    conn = sqlite3.connect(DB_PATH)
    rows = conn.execute(
        "SELECT id, title, url, filepath, size, duration, thumbnail, platform, added_at "
        "FROM history ORDER BY added_at DESC"
    ).fetchall()
    conn.close()
    return rows


def delete_history_item(item_id: int):
    _init_db()
    conn = sqlite3.connect(DB_PATH)
    conn.execute("DELETE FROM history WHERE id=?", (item_id,))
    conn.commit()
    conn.close()


def clear_history():
    _init_db()
    conn = sqlite3.connect(DB_PATH)
    conn.execute("DELETE FROM history")
    conn.commit()
    conn.close()


# ─────────────────────────────────────────────
#  Format Helpers
# ─────────────────────────────────────────────

def _build_quality_label(fmt: dict) -> str:
    """Convert a yt-dlp format dict to a human-readable quality label."""
    vcodec = fmt.get("vcodec", "none")
    acodec = fmt.get("acodec", "none")
    height = fmt.get("height")
    ext = fmt.get("ext", "")
    tbr = fmt.get("tbr")

    if vcodec == "none":
        abr = fmt.get("abr") or tbr or 0
        return f"Audio only — {ext.upper()} {int(abr)}kbps"

    res = f"{height}p" if height else "Unknown"
    bitrate = f" ~{int(tbr)}kbps" if tbr else ""
    return f"{res} — {ext.upper()}{bitrate}"


def fetch_formats(url: str, extract_playlist: bool = False) -> dict:
    """
    Fetch available formats for a URL without downloading.
    Returns a dict with keys: title, thumbnail, duration, formats (list), is_playlist, entries.
    """
    ydl_opts = {
        "quiet": True,
        "no_warnings": True,
        "skip_download": True,
        "socket_timeout": 15,
        "noplaylist": not extract_playlist,
    }
    
    if extract_playlist:
        ydl_opts["extract_flat"] = "in_playlist"
        ydl_opts["playlistend"] = 200

    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        info = ydl.extract_info(url, download=False)

    if not info:
        raise ValueError("Could not extract video information (no data returned).")

    result = {
        "title": info.get("title", "Unknown"),
        "thumbnail": info.get("thumbnail"),
        "duration": info.get("duration"),
        "uploader": info.get("uploader", ""),
        "is_playlist": info.get("_type") == "playlist",
        "entries": [],
        "formats": [],
        "raw": info,
    }

    if result["is_playlist"]:
        result["entries"] = info.get("entries", [])
    else:
        raw_formats = info.get("formats", [])
        # Filter: only keep formats with video or audio
        seen_labels = set()
        quality_list = []

        # Add audio-only preset first
        quality_list.append({
            "id": "bestaudio",
            "label": "🎵 Audio Only — MP3 320kbps",
            "type": "audio",
        })

        # Video formats — descending by height
        video_fmts = sorted(
            [f for f in raw_formats if f.get("vcodec") != "none" and f.get("height")],
            key=lambda x: x.get("height", 0),
            reverse=True,
        )

        for fmt in video_fmts:
            label = _build_quality_label(fmt)
            if label not in seen_labels:
                seen_labels.add(label)
                quality_list.append({
                    "id": fmt.get("format_id"),
                    "label": f"🎬 {label}",
                    "height": fmt.get("height", 0),
                    "type": "video",
                    "ext": fmt.get("ext", "mp4"),
                })

        result["formats"] = quality_list

    return result


# ─────────────────────────────────────────────
#  Downloader Class
# ─────────────────────────────────────────────

class Downloader:
    """
    Threaded yt-dlp downloader with progress callbacks and cancellation support.
    """

    def __init__(self):
        self._cancel_flag = threading.Event()
        self._thread: Optional[threading.Thread] = None

    def cancel(self):
        self._cancel_flag.set()
        logger.info("Download cancellation requested.")

    def is_running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def download(
        self,
        url: str,
        output_dir: str,
        format_id: str = "bestvideo+bestaudio/best",
        audio_only: bool = False,
        preferred_ext: str = "mp4",
        speed_limit: Optional[str] = None,
        download_subtitles: bool = False,
        on_progress: Optional[Callable[[dict], None]] = None,
        on_complete: Optional[Callable[[str], None]] = None,
        on_error: Optional[Callable[[str], None]] = None,
        video_info: Optional[dict] = None,
    ):
        """Start a download in a background thread."""
        self._cancel_flag.clear()
        self._thread = threading.Thread(
            target=self._run,
            args=(
                url, output_dir, format_id, audio_only,
                preferred_ext, speed_limit, download_subtitles,
                on_progress, on_complete, on_error, video_info,
            ),
            daemon=True,
        )
        self._thread.start()

    def download_playlist(
        self,
        url: str,
        output_dir: str,
        audio_only: bool = False,
        preferred_ext: str = "mp4",
        on_progress: Optional[Callable[[dict], None]] = None,
        on_complete: Optional[Callable[[str], None]] = None,
        on_error: Optional[Callable[[str], None]] = None,
    ):
        """Download an entire playlist in a background thread."""
        self._cancel_flag.clear()
        self._thread = threading.Thread(
            target=self._run_playlist,
            args=(url, output_dir, audio_only, preferred_ext, on_progress, on_complete, on_error),
            daemon=True,
        )
        self._thread.start()

    # ── Internal ──────────────────────────────

    def _build_opts(
        self,
        output_dir: str,
        format_id: str,
        audio_only: bool,
        preferred_ext: str,
        speed_limit: Optional[str],
        download_subtitles: bool,
        progress_hook: Callable,
    ) -> dict:
        outtmpl = str(Path(output_dir) / "%(title)s.%(ext)s")

        postprocessors = []
        if audio_only:
            format_id = "bestaudio/best"
            postprocessors.append({
                "key": "FFmpegExtractAudio",
                "preferredcodec": "mp3",
                "preferredquality": "320",
            })
            postprocessors.append({
                "key": "EmbedThumbnail",
            })
            postprocessors.append({
                "key": "FFmpegMetadata",
                "add_metadata": True,
            })
        else:
            postprocessors.append({
                "key": "FFmpegVideoConvertor",
                "preferedformat": preferred_ext,
            })

        opts = {
            "format": format_id,
            "outtmpl": outtmpl,
            "progress_hooks": [progress_hook],
            "postprocessors": postprocessors,
            "writethumbnail": audio_only,
            "quiet": True,
            "no_warnings": True,
            "merge_output_format": preferred_ext if not audio_only else None,
            "continuedl": True,           # Resume incomplete downloads
            "retries": 5,
            "fragment_retries": 5,
            "ignoreerrors": False,
        }

        ffmpeg_cmd = find_ffmpeg()
        if ffmpeg_cmd:
            opts["ffmpeg_location"] = ffmpeg_cmd

        if speed_limit:
            opts["ratelimit"] = speed_limit

        if download_subtitles:
            opts["writesubtitles"] = True
            opts["subtitleslangs"] = ["en", "ar"]
            opts["writeautomaticsub"] = True

        return opts

    def _run(
        self,
        url, output_dir, format_id, audio_only,
        preferred_ext, speed_limit, download_subtitles,
        on_progress, on_complete, on_error, video_info,
    ):
        downloaded_path = [None]
        title = [video_info.get("title", "Unknown") if video_info else "Unknown"]
        thumbnail = [video_info.get("thumbnail") if video_info else None]
        duration = [video_info.get("duration") if video_info else None]

        def hook(d):
            if self._cancel_flag.is_set():
                raise yt_dlp.utils.DownloadError("Cancelled by user")

            status = d.get("status")
            if status == "downloading":
                import re
                def clean_ansi(text):
                    return re.sub(r'\x1b\[[0-9;]*[a-zA-Z]', '', text).strip()
                
                raw_pct_str = d.get("_percent_str", "0%")
                raw_pct = clean_ansi(raw_pct_str).replace("%", "")
                try:
                    pct_float = float(raw_pct)
                except ValueError:
                    pct_float = 0.0

                info = {
                    "status": "downloading",
                    "percent": clean_ansi(raw_pct_str),
                    "percent_float": pct_float,
                    "speed": clean_ansi(d.get("_speed_str", "—")),
                    "eta": clean_ansi(d.get("_eta_str", "—")),
                    "downloaded": d.get("downloaded_bytes", 0),
                    "total": d.get("total_bytes") or d.get("total_bytes_estimate", 0),
                    "filename": d.get("filename", ""),
                }
                if on_progress:
                    on_progress(info)

            elif status == "finished":
                downloaded_path[0] = d.get("filename")
                if on_progress:
                    on_progress({"status": "converting", "percent": "100%", "percent_float": 100.0})

        opts = self._build_opts(
            output_dir, format_id, audio_only,
            preferred_ext, speed_limit, download_subtitles, hook,
        )
        opts["noplaylist"] = True  # Strict single video enforcement

        try:
            with yt_dlp.YoutubeDL(opts) as ydl:
                info = ydl.extract_info(url, download=True)
                if not title[0] or title[0] == "Unknown":
                    title[0] = info.get("title", "Unknown")
                if not thumbnail[0]:
                    thumbnail[0] = info.get("thumbnail")
                if not duration[0]:
                    duration[0] = info.get("duration")

            # Log to history
            final_path = downloaded_path[0] or str(Path(output_dir) / f"{sanitize_filename(title[0])}.{preferred_ext}")
            size = Path(final_path).stat().st_size if Path(final_path).exists() else None
            add_history(
                title=title[0],
                url=url,
                filepath=final_path,
                size=size,
                duration=duration[0],
                thumbnail=thumbnail[0],
            )

            if on_complete:
                on_complete(final_path)

        except yt_dlp.utils.DownloadError as e:
            msg = str(e)
            logger.error(f"DownloadError: {msg}")
            if on_error:
                on_error(self._friendly_error(msg))
        except Exception as e:
            logger.exception("Unexpected download error")
            if on_error:
                on_error(str(e))

    def _run_playlist(
        self,
        url, output_dir, audio_only, preferred_ext,
        on_progress, on_complete, on_error,
    ):
        format_id = "bestaudio/best" if audio_only else "bestvideo+bestaudio/best"

        def hook(d):
            if self._cancel_flag.is_set():
                raise yt_dlp.utils.DownloadError("Cancelled by user")
            status = d.get("status")
            if status == "downloading":
                import re
                def clean_ansi(text):
                    return re.sub(r'\x1b\[[0-9;]*[a-zA-Z]', '', text).strip()
                
                raw_pct_str = d.get("_percent_str", "0%")
                raw_pct = clean_ansi(raw_pct_str).replace("%", "")
                try:
                    pct_float = float(raw_pct)
                except ValueError:
                    pct_float = 0.0

                info = {
                    "status": "downloading",
                    "percent": clean_ansi(raw_pct_str),
                    "percent_float": pct_float,
                    "speed": clean_ansi(d.get("_speed_str", "—")),
                    "eta": clean_ansi(d.get("_eta_str", "—")),
                    "filename": d.get("filename", ""),
                }
                if on_progress:
                    on_progress(info)
            elif status == "finished":
                if on_progress:
                    on_progress({"status": "converting", "percent": "100%", "percent_float": 100.0})

        opts = self._build_opts(output_dir, format_id, audio_only, preferred_ext, None, False, hook)
        opts["outtmpl"] = str(Path(output_dir) / "%(playlist_title)s" / "%(title)s.%(ext)s")

        try:
            with yt_dlp.YoutubeDL(opts) as ydl:
                ydl.extract_info(url, download=True)
            if on_complete:
                on_complete(output_dir)
        except Exception as e:
            logger.exception("Playlist download error")
            if on_error:
                on_error(self._friendly_error(str(e)))

    @staticmethod
    def _friendly_error(msg: str) -> str:
        if "cancelled" in msg.lower():
            return "⛔ Download cancelled."
        if "not available" in msg.lower():
            return "❌ Video not available in your region (geo-restricted)."
        if "private" in msg.lower():
            return "🔒 This video is private."
        if "does not exist" in msg.lower() or "removed" in msg.lower():
            return "🗑️ Video has been removed or doesn't exist."
        if "network" in msg.lower() or "connection" in msg.lower():
            return "🌐 Network error. Check your internet connection."
        if "no space" in msg.lower():
            return "💾 Not enough disk space."
        return f"❌ Error: {msg[:200]}"
