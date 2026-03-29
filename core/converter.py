"""
core/converter.py
-----------------
Audio/video conversion helpers (wraps ffmpeg via yt-dlp postprocessors).
Also provides ffmpeg detection and auto-download utilities.
"""

import os
import sys
import shutil
import logging
import subprocess
import urllib.request
import zipfile
import tempfile
from pathlib import Path
from typing import Optional, Callable

logger = logging.getLogger("video_downloader.converter")


# ─────────────────────────────────────────────
#  ffmpeg Detection
# ─────────────────────────────────────────────

FFMPEG_LOCAL_DIR = Path.home() / ".video_downloader" / "ffmpeg"


def find_ffmpeg() -> Optional[str]:
    """Return path to ffmpeg binary, checking PATH and local cache."""
    # 1. Check system PATH
    system_ffmpeg = shutil.which("ffmpeg")
    if system_ffmpeg:
        logger.info(f"Found ffmpeg on PATH: {system_ffmpeg}")
        return system_ffmpeg

    # 2. Check local bundled copy
    local = FFMPEG_LOCAL_DIR / ("ffmpeg.exe" if sys.platform == "win32" else "ffmpeg")
    if local.exists():
        logger.info(f"Found local ffmpeg: {local}")
        return str(local)

    return None


def get_ffmpeg_path() -> str:
    """
    Return ffmpeg path or raise RuntimeError if not found.
    Call download_ffmpeg_windows() first if needed.
    """
    path = find_ffmpeg()
    if not path:
        raise RuntimeError(
            "ffmpeg not found.\n"
            "Please install ffmpeg and add it to your PATH,\n"
            "or click 'Download ffmpeg' in the Settings panel."
        )
    return path


def ffmpeg_version() -> str:
    """Return ffmpeg version string or 'Not found'."""
    path = find_ffmpeg()
    if not path:
        return "Not found"
    try:
        result = subprocess.run(
            [path, "-version"],
            capture_output=True, text=True, timeout=5
        )
        first_line = result.stdout.split("\n")[0]
        return first_line
    except Exception as e:
        return f"Error: {e}"


# ─────────────────────────────────────────────
#  Auto-Download ffmpeg (Windows)
# ─────────────────────────────────────────────

FFMPEG_WIN_URL = (
    "https://github.com/BtbN/FFmpeg-Builds/releases/download/latest/"
    "ffmpeg-master-latest-win64-gpl.zip"
)


def download_ffmpeg_windows(
    on_progress: Optional[Callable] = None,
    on_complete: Optional[Callable] = None,
    on_error: Optional[Callable] = None,
):
    """
    Download and extract a portable ffmpeg build for Windows.
    Runs in the calling thread — launch in a Thread for non-blocking UI.
    """
    import threading

    def _run():
        try:
            FFMPEG_LOCAL_DIR.mkdir(parents=True, exist_ok=True)
            zip_path = FFMPEG_LOCAL_DIR / "ffmpeg.zip"

            logger.info("Downloading ffmpeg …")
            if on_progress:
                on_progress("Downloading ffmpeg… (this may take a minute)")

            def _reporthook(count, block_size, total_size):
                if total_size > 0 and on_progress:
                    pct = int(count * block_size * 100 / total_size)
                    on_progress(f"Downloading ffmpeg… {min(pct, 100)}%")

            urllib.request.urlretrieve(FFMPEG_WIN_URL, zip_path, reporthook=_reporthook)

            if on_progress:
                on_progress("Extracting ffmpeg…")

            with zipfile.ZipFile(zip_path, "r") as zf:
                # Find ffmpeg.exe inside the archive
                exe_names = [n for n in zf.namelist() if n.endswith("/bin/ffmpeg.exe")]
                if not exe_names:
                    raise FileNotFoundError("ffmpeg.exe not found in archive")
                zf.extract(exe_names[0], FFMPEG_LOCAL_DIR)
                # Move to expected location
                extracted = FFMPEG_LOCAL_DIR / exe_names[0]
                target = FFMPEG_LOCAL_DIR / "ffmpeg.exe"
                extracted.rename(target)

            zip_path.unlink(missing_ok=True)
            logger.info(f"ffmpeg installed at: {target}")

            if on_complete:
                on_complete(str(target))

        except Exception as e:
            logger.exception("ffmpeg download failed")
            if on_error:
                on_error(str(e))

    t = threading.Thread(target=_run, daemon=True)
    t.start()


