"""
utils/helpers.py
----------------
Utility functions: URL validation, formatting, disk space, logging setup.
"""

import os
import re
import logging
import urllib.parse
from pathlib import Path


# ─────────────────────────────────────────────
#  Logging
# ─────────────────────────────────────────────

def setup_logging(log_file: str = "video_downloader.log") -> logging.Logger:
    """Configure root logger to write to file + console."""
    log_path = Path(log_file)
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        handlers=[
            logging.FileHandler(log_path, encoding="utf-8"),
            logging.StreamHandler(),
        ],
    )
    return logging.getLogger("video_downloader")


# ─────────────────────────────────────────────
#  URL Helpers
# ─────────────────────────────────────────────

SUPPORTED_DOMAINS = [
    "youtube.com", "youtu.be",
    "tiktok.com",
    "instagram.com",
    "facebook.com", "fb.watch",
    "twitter.com", "x.com",
    "vimeo.com",
    "dailymotion.com",
    "twitch.tv",
    "reddit.com",
]


def is_valid_url(url: str) -> bool:
    """Return True if the string is a syntactically valid HTTP/HTTPS URL."""
    try:
        parsed = urllib.parse.urlparse(url.strip())
        return parsed.scheme in ("http", "https") and bool(parsed.netloc)
    except Exception:
        return False


def is_playlist_url(url: str) -> bool:
    """Detect YouTube playlist URLs."""
    return "list=" in url and "youtube" in url


def sanitize_filename(name: str, max_length: int = 200) -> str:
    """Remove or replace characters that are invalid in filenames."""
    name = re.sub(r'[\\/*?:"<>|]', "_", name)
    name = name.strip(". ")
    return name[:max_length] if len(name) > max_length else name


# ─────────────────────────────────────────────
#  Disk / Size Helpers
# ─────────────────────────────────────────────

def get_free_space(path: str) -> int:
    """Return free disk space in bytes for the given path."""
    try:
        st = os.statvfs(path)
        return st.f_bavail * st.f_frsize
    except AttributeError:
        # Windows
        import ctypes
        free_bytes = ctypes.c_ulonglong(0)
        ctypes.windll.kernel32.GetDiskFreeSpaceExW(  # type: ignore[attr-defined]
            ctypes.c_wchar_p(path), None, None, ctypes.pointer(free_bytes)
        )
        return free_bytes.value


def format_size(num_bytes: float) -> str:
    """Human-readable file size string."""
    if num_bytes is None:
        return "Unknown"
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if abs(num_bytes) < 1024.0:
            return f"{num_bytes:.1f} {unit}"
        num_bytes /= 1024.0
    return f"{num_bytes:.1f} PB"


def format_speed(bytes_per_sec: float) -> str:
    """Human-readable download speed string."""
    if bytes_per_sec is None:
        return "—"
    return f"{format_size(bytes_per_sec)}/s"


def format_eta(seconds: float) -> str:
    """Human-readable ETA string."""
    if seconds is None:
        return "—"
    seconds = int(seconds)
    if seconds < 60:
        return f"{seconds}s"
    elif seconds < 3600:
        m, s = divmod(seconds, 60)
        return f"{m}m {s}s"
    else:
        h, rem = divmod(seconds, 3600)
        m, s = divmod(rem, 60)
        return f"{h}h {m}m"


def format_duration(seconds: int) -> str:
    """Format a duration in seconds to HH:MM:SS or MM:SS."""
    if not seconds:
        return "0:00"
    h, rem = divmod(int(seconds), 3600)
    m, s = divmod(rem, 60)
    if h:
        return f"{h}:{m:02d}:{s:02d}"
    return f"{m}:{s:02d}"


# ─────────────────────────────────────────────
#  Default Paths
# ─────────────────────────────────────────────

def get_default_download_dir() -> str:
    """Return the user's Downloads folder (cross-platform)."""
    home = Path.home()
    downloads = home / "Downloads"
    downloads.mkdir(parents=True, exist_ok=True)
    return str(downloads)
