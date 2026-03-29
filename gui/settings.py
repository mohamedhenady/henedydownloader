"""
gui/settings.py
---------------
Settings dialog — default download path, quality, speed limit, ffmpeg auto-download.
Settings are persisted to ~/.video_downloader/settings.json
"""

import json
import threading
import logging
from pathlib import Path
from tkinter import filedialog
import customtkinter as ctk

from core.converter import find_ffmpeg, ffmpeg_version, download_ffmpeg_windows
from utils.helpers import get_default_download_dir

logger = logging.getLogger("video_downloader.settings")

SETTINGS_FILE = Path.home() / ".video_downloader" / "settings.json"

DEFAULTS = {
    "download_dir": get_default_download_dir(),
    "default_quality": "bestvideo+bestaudio/best",
    "preferred_ext": "mp4",
    "speed_limit": "",          # e.g. "2M" for 2 MB/s, empty = unlimited
    "download_subtitles": False,
    "theme": "dark",
    "color_theme": "blue",
    "auto_paste": True,
}


# ─────────────────────────────────────────────
#  Settings I/O
# ─────────────────────────────────────────────

def load_settings() -> dict:
    if SETTINGS_FILE.exists():
        try:
            with open(SETTINGS_FILE, encoding="utf-8") as f:
                stored = json.load(f)
            # Merge with defaults so new keys always exist
            merged = {**DEFAULTS, **stored}
            return merged
        except Exception:
            pass
    return dict(DEFAULTS)


def save_settings(settings: dict):
    SETTINGS_FILE.parent.mkdir(parents=True, exist_ok=True)
    with open(SETTINGS_FILE, "w", encoding="utf-8") as f:
        json.dump(settings, f, indent=2, ensure_ascii=False)


# ─────────────────────────────────────────────
#  Settings Dialog
# ─────────────────────────────────────────────

class SettingsDialog(ctk.CTkToplevel):
    """Modal settings window."""

    def __init__(self, parent, settings: dict, on_save=None):
        super().__init__(parent)
        self.title("⚙️ Settings")
        self.geometry("520x560")
        self.resizable(False, False)
        self.grab_set()  # Modal
        self.focus_set()

        self._settings = dict(settings)
        self._on_save = on_save

        self._build_ui()
        self._load_values()

    # ── UI Construction ────────────────────────

    def _build_ui(self):
        self.grid_columnconfigure(0, weight=1)

        # ── Title
        ctk.CTkLabel(
            self, text="Settings", font=ctk.CTkFont(size=20, weight="bold")
        ).grid(row=0, column=0, pady=(20, 10), padx=24, sticky="w")

        self._frame = ctk.CTkScrollableFrame(self, corner_radius=12)
        self._frame.grid(row=1, column=0, sticky="nsew", padx=12, pady=(0, 8))
        self._frame.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(1, weight=1)

        row = 0

        # ── Download Directory
        self._section("📁 Download Directory", row)
        row += 1
        self._dir_var = ctk.StringVar()
        dir_frame = ctk.CTkFrame(self._frame, fg_color="transparent")
        dir_frame.grid(row=row, column=0, columnspan=2, sticky="ew", padx=8, pady=(0, 12))
        dir_frame.grid_columnconfigure(0, weight=1)
        ctk.CTkEntry(dir_frame, textvariable=self._dir_var, height=36).grid(
            row=0, column=0, sticky="ew", padx=(0, 8)
        )
        ctk.CTkButton(
            dir_frame, text="Browse", width=80, height=36, command=self._browse_dir
        ).grid(row=0, column=1)
        row += 1

        # ── Default Quality
        self._section("🎬 Default Quality", row)
        row += 1
        self._quality_var = ctk.StringVar(value="Best Available")
        quality_opts = ["Best Available", "1080p", "720p", "480p", "360p", "Audio Only (MP3)"]
        self._quality_map = {
            "Best Available": "bestvideo+bestaudio/best",
            "1080p": "bestvideo[height<=1080]+bestaudio/best",
            "720p": "bestvideo[height<=720]+bestaudio/best",
            "480p": "bestvideo[height<=480]+bestaudio/best",
            "360p": "bestvideo[height<=360]+bestaudio/best",
            "Audio Only (MP3)": "bestaudio/best",
        }
        self._quality_reverse = {v: k for k, v in self._quality_map.items()}

        ctk.CTkOptionMenu(
            self._frame,
            variable=self._quality_var,
            values=quality_opts,
            height=36,
        ).grid(row=row, column=0, columnspan=2, sticky="ew", padx=8, pady=(0, 12))
        row += 1

        # ── Preferred Format
        self._section("📦 Preferred Video Format", row)
        row += 1
        self._ext_var = ctk.StringVar(value="mp4")
        ctk.CTkOptionMenu(
            self._frame,
            variable=self._ext_var,
            values=["mp4", "mkv", "webm"],
            height=36,
        ).grid(row=row, column=0, columnspan=2, sticky="ew", padx=8, pady=(0, 12))
        row += 1

        # ── Speed Limit
        self._section("🚀 Speed Limit (empty = unlimited)", row)
        row += 1
        self._speed_var = ctk.StringVar()
        speed_frame = ctk.CTkFrame(self._frame, fg_color="transparent")
        speed_frame.grid(row=row, column=0, columnspan=2, sticky="ew", padx=8, pady=(0, 4))

        ctk.CTkEntry(
            speed_frame,
            textvariable=self._speed_var,
            placeholder_text="e.g. 2M, 500K",
            height=36,
            width=200,
        ).pack(side="left", padx=(0, 8))
        ctk.CTkLabel(speed_frame, text="bytes/s suffix: K, M, G", text_color="gray").pack(side="left")
        row += 1

        # ── Subtitles
        self._section("📝 Download Subtitles", row)
        row += 1
        self._subs_var = ctk.BooleanVar()
        ctk.CTkSwitch(
            self._frame, text="Download subtitles (EN & AR)", variable=self._subs_var
        ).grid(row=row, column=0, columnspan=2, sticky="w", padx=8, pady=(0, 12))
        row += 1

        # ── Auto Paste
        self._section("📋 Auto-Paste from Clipboard", row)
        row += 1
        self._paste_var = ctk.BooleanVar()
        ctk.CTkSwitch(
            self._frame, text="Auto-paste URL when window gains focus", variable=self._paste_var
        ).grid(row=row, column=0, columnspan=2, sticky="w", padx=8, pady=(0, 12))
        row += 1

        # ── Theme
        self._section("🎨 Appearance Theme", row)
        row += 1
        self._theme_var = ctk.StringVar()
        ctk.CTkSegmentedButton(
            self._frame,
            values=["dark", "light", "system"],
            variable=self._theme_var,
        ).grid(row=row, column=0, columnspan=2, sticky="w", padx=8, pady=(0, 12))
        row += 1

        # ── ffmpeg Status
        self._section("🔧 ffmpeg", row)
        row += 1
        ffmpeg_path = find_ffmpeg()
        status_color = "#22c55e" if ffmpeg_path else "#ef4444"
        status_text = f"✅ {ffmpeg_version()}" if ffmpeg_path else "❌ Not found"
        self._ffmpeg_label = ctk.CTkLabel(
            self._frame, text=status_text, text_color=status_color,
            font=ctk.CTkFont(size=12)
        )
        self._ffmpeg_label.grid(row=row, column=0, columnspan=2, sticky="w", padx=8, pady=(0, 6))
        row += 1

        if not ffmpeg_path:
            ctk.CTkButton(
                self._frame,
                text="⬇️ Auto-Download ffmpeg (Windows)",
                command=self._download_ffmpeg,
                fg_color="#7c3aed",
                hover_color="#6d28d9",
            ).grid(row=row, column=0, columnspan=2, sticky="w", padx=8, pady=(0, 12))
            row += 1

        # ── Buttons
        btn_frame = ctk.CTkFrame(self, fg_color="transparent")
        btn_frame.grid(row=2, column=0, sticky="ew", padx=12, pady=12)
        btn_frame.grid_columnconfigure((0, 1), weight=1)

        ctk.CTkButton(
            btn_frame, text="✅ Save", command=self._save,
            fg_color="#3b82f6", hover_color="#2563eb", height=40
        ).grid(row=0, column=0, padx=4, sticky="ew")

        ctk.CTkButton(
            btn_frame, text="❌ Cancel", command=self.destroy,
            fg_color="transparent", border_width=1, height=40,
            text_color=("gray10", "gray90"),
        ).grid(row=0, column=1, padx=4, sticky="ew")

    def _section(self, text, row):
        ctk.CTkLabel(
            self._frame, text=text,
            font=ctk.CTkFont(size=12, weight="bold"),
            text_color=("gray40", "gray60"),
        ).grid(row=row, column=0, columnspan=2, sticky="w", padx=8, pady=(12, 2))

    # ── Actions ───────────────────────────────

    def _load_values(self):
        self._dir_var.set(self._settings.get("download_dir", get_default_download_dir()))
        raw_q = self._settings.get("default_quality", "bestvideo+bestaudio/best")
        self._quality_var.set(self._quality_reverse.get(raw_q, "Best Available"))
        self._ext_var.set(self._settings.get("preferred_ext", "mp4"))
        self._speed_var.set(self._settings.get("speed_limit", ""))
        self._subs_var.set(self._settings.get("download_subtitles", False))
        self._paste_var.set(self._settings.get("auto_paste", True))
        self._theme_var.set(self._settings.get("theme", "dark"))

    def _browse_dir(self):
        d = filedialog.askdirectory(initialdir=self._dir_var.get())
        if d:
            self._dir_var.set(d)

    def _save(self):
        self._settings["download_dir"] = self._dir_var.get()
        self._settings["default_quality"] = self._quality_map.get(
            self._quality_var.get(), "bestvideo+bestaudio/best"
        )
        self._settings["preferred_ext"] = self._ext_var.get()
        self._settings["speed_limit"] = self._speed_var.get().strip()
        self._settings["download_subtitles"] = self._subs_var.get()
        self._settings["auto_paste"] = self._paste_var.get()
        self._settings["theme"] = self._theme_var.get()

        save_settings(self._settings)
        ctk.set_appearance_mode(self._settings["theme"])

        if self._on_save:
            self._on_save(self._settings)
        self.destroy()

    def _download_ffmpeg(self):
        self._ffmpeg_label.configure(text="⏳ Downloading ffmpeg…", text_color="#f59e0b")

        def progress(msg):
            try:
                self._ffmpeg_label.configure(text=msg)
            except Exception:
                pass

        def complete(path):
            try:
                self._ffmpeg_label.configure(text=f"✅ {path}", text_color="#22c55e")
            except Exception:
                pass

        def error(msg):
            try:
                self._ffmpeg_label.configure(text=f"❌ {msg}", text_color="#ef4444")
            except Exception:
                pass

        download_ffmpeg_windows(on_progress=progress, on_complete=complete, on_error=error)
