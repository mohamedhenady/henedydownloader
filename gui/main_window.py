"""
gui/main_window.py
------------------
Main application window — URL input, format fetch, quality selector,
thumbnail preview, progress tracking, download queue, and more.
"""

import os
import threading
import logging
import io
from pathlib import Path
from tkinter import filedialog
from typing import Optional

import customtkinter as ctk
from PIL import Image, ImageTk
import requests

from core.downloader import Downloader, fetch_formats
from core.converter import find_ffmpeg
from gui.settings import SettingsDialog, load_settings, save_settings
from gui.history import HistoryWindow
from utils.helpers import (
    is_valid_url, is_playlist_url, format_size, format_duration,
    format_speed, get_default_download_dir,
)

logger = logging.getLogger("video_downloader.main_window")

# ── Colors ────────────────────────────────────
ACCENT        = "#3b82f6"   # Blue
ACCENT_HOVER  = "#2563eb"
SUCCESS       = "#22c55e"
WARNING       = "#f59e0b"
DANGER        = "#ef4444"
PURPLE        = "#8b5cf6"
PURPLE_HOVER  = "#7c3aed"


class MainWindow(ctk.CTk):
    """Universal Video Downloader — main window."""

    def __init__(self):
        super().__init__()

        self._settings = load_settings()
        self._apply_theme()

        self.title("Henedy Downloader | 01025272689")
        self.geometry("860x850")
        self.minsize(700, 700)

        self._downloader = Downloader()
        self._video_info: Optional[dict] = None
        self._formats: list = []
        self._is_playlist = False
        self._thumbnail_image = None  # Keep reference alive
        self._queue: list[dict] = []  # Pending downloads

        self._build_ui()
        self._check_ffmpeg()
        self._bind_events()

    # ── Theme ─────────────────────────────────

    def _apply_theme(self):
        ctk.set_appearance_mode(self._settings.get("theme", "dark"))
        ctk.set_default_color_theme(self._settings.get("color_theme", "blue"))

    # ── UI Construction ───────────────────────

    def _build_ui(self):
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(2, weight=1)

        self._build_topbar()
        self._build_input_section()
        
        # Build 2-column main split layout
        split_frame = ctk.CTkFrame(self, fg_color="transparent")
        split_frame.grid(row=2, column=0, sticky="nsew", padx=12, pady=(8, 10))
        split_frame.grid_columnconfigure(0, weight=5) # Left Side
        split_frame.grid_columnconfigure(1, weight=4) # Right Side
        split_frame.grid_rowconfigure(0, weight=1)    # Maximize height

        left_side = ctk.CTkFrame(split_frame, fg_color="transparent")
        left_side.grid(row=0, column=0, sticky="nsew", padx=(0, 6))
        left_side.grid_columnconfigure(0, weight=1)
        left_side.grid_rowconfigure(2, weight=1) # Let Queue expand
        
        self._build_thumbnail(left_side)
        self._build_progress(left_side)
        self._build_queue(left_side)

        right_side = ctk.CTkFrame(split_frame, fg_color="transparent")
        right_side.grid(row=0, column=1, sticky="nsew", padx=(6, 0))
        right_side.grid_columnconfigure(0, weight=1)
        right_side.grid_rowconfigure(0, weight=1) # Options expand
        
        self._build_options(right_side)

        self._build_status_bar()

    def _build_topbar(self):
        bar = ctk.CTkFrame(self, corner_radius=0, fg_color=("gray88", "gray13"))
        bar.grid(row=0, column=0, sticky="ew")
        bar.grid_columnconfigure(1, weight=1)

        # Logo
        ctk.CTkLabel(
            bar,
            text="⬇️  Henedy Downloader",
            font=ctk.CTkFont(family="Segoe UI", size=16, weight="bold"),
        ).grid(row=0, column=0, padx=16, pady=10, sticky="w")

        # Right-side buttons
        btn_frame = ctk.CTkFrame(bar, fg_color="transparent")
        btn_frame.grid(row=0, column=2, padx=12, pady=6)

        ctk.CTkButton(
            btn_frame, text="📋 History", width=100, height=32,
            command=self._open_history,
            fg_color=PURPLE, hover_color=PURPLE_HOVER,
        ).pack(side="left", padx=4)

        ctk.CTkButton(
            btn_frame, text="⚙️ Settings", width=100, height=32,
            command=self._open_settings,
            fg_color="transparent", border_width=1,
            text_color=("gray10", "gray90"),
        ).pack(side="left", padx=4)

        # Theme toggle
        self._theme_switch = ctk.CTkSwitch(
            btn_frame, text="🌙", width=52,
            command=self._toggle_theme,
            onvalue="dark", offvalue="light",
        )
        self._theme_switch.pack(side="left", padx=(8, 0))
        if self._settings.get("theme") == "dark":
            self._theme_switch.select()

    def _build_input_section(self):
        card = self._card(row=1, padx=12, pady=(8, 0))
        card.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            card, text="Enter Video / Playlist URL",
            font=ctk.CTkFont(size=12, weight="bold"),
        ).grid(row=0, column=0, columnspan=3, sticky="w", padx=16, pady=(10, 4))

        # URL input row
        url_row = ctk.CTkFrame(card, fg_color="transparent")
        url_row.grid(row=1, column=0, columnspan=3, sticky="ew", padx=12, pady=(0, 8))
        url_row.grid_columnconfigure(0, weight=1)

        self._url_var = ctk.StringVar()
        self._url_entry = ctk.CTkEntry(
            url_row,
            textvariable=self._url_var,
            placeholder_text="https://www.youtube.com/watch?v=…  or paste playlist link",
            height=36,
            font=ctk.CTkFont(size=13),
        )
        self._url_entry.grid(row=0, column=0, sticky="ew", padx=(0, 8))

        ctk.CTkButton(
            url_row, text="📋 Paste", width=68, height=36,
            command=self._paste_url,
            fg_color=("gray80", "gray30"),
            text_color=("gray10", "gray90"),
            hover_color=("gray70", "gray40"),
        ).grid(row=0, column=1, padx=(0, 6))

        self._fetch_btn = ctk.CTkButton(
            url_row, text="🔍 Fetch Info", width=100, height=36,
            command=self._fetch_info,
            fg_color=ACCENT, hover_color=ACCENT_HOVER,
            font=ctk.CTkFont(size=13, weight="bold"),
        )
        self._fetch_btn.grid(row=0, column=2)

        # Fetch mode row
        mode_row = ctk.CTkFrame(card, fg_color="transparent")
        mode_row.grid(row=2, column=0, columnspan=3, sticky="w", padx=16, pady=(0, 6))
        
        ctk.CTkLabel(mode_row, text="Link Type:", font=ctk.CTkFont(size=12)).pack(side="left", padx=(0, 10))
        self._fetch_mode_var = ctk.StringVar(value="Single Video")
        ctk.CTkSegmentedButton(
            mode_row,
            values=["Single Video", "Full Playlist"],
            variable=self._fetch_mode_var,
            font=ctk.CTkFont(size=12)
        ).pack(side="left")

        # Output dir row
        dir_row = ctk.CTkFrame(card, fg_color="transparent")
        dir_row.grid(row=3, column=0, columnspan=3, sticky="ew", padx=12, pady=(0, 14))
        dir_row.grid_columnconfigure(1, weight=1)

        ctk.CTkLabel(dir_row, text="Save to:", font=ctk.CTkFont(size=12)).grid(
            row=0, column=0, padx=(0, 8)
        )
        self._dir_var = ctk.StringVar(value=self._settings.get("download_dir", get_default_download_dir()))
        ctk.CTkEntry(dir_row, textvariable=self._dir_var, height=34).grid(
            row=0, column=1, sticky="ew", padx=(0, 8)
        )
        ctk.CTkButton(
            dir_row, text="📁", width=38, height=34,
            command=self._browse_dir,
            fg_color=("gray80", "gray30"), text_color=("gray10", "gray90"),
            hover_color=("gray70", "gray40"),
        ).grid(row=0, column=2)

    def _build_thumbnail(self, parent):
        thumb_card = self._card_in(parent, row=0, col=0, pady=(0, 6))
        thumb_card.grid_propagate(False)
        thumb_card.grid_columnconfigure(0, weight=1)

        self._thumb_label = ctk.CTkLabel(
            thumb_card, text="🎬\n\nFetch a URL to\nsee thumbnail",
            font=ctk.CTkFont(size=12), text_color="gray", justify="center"
        )
        self._thumb_label.pack(expand=True, fill="both", padx=12, pady=12)

        self._video_title_label = ctk.CTkLabel(
            thumb_card, text="", font=ctk.CTkFont(size=12, weight="bold"),
            wraplength=200, justify="center"
        )
        self._video_title_label.pack(padx=8, pady=(0, 4))

        self._video_meta_label = ctk.CTkLabel(
            thumb_card, text="", font=ctk.CTkFont(size=11),
            text_color="gray", justify="center"
        )
        self._video_meta_label.pack(padx=8, pady=(0, 10))

    def _build_progress(self, parent):
        card = self._card_in(parent, row=1, col=0, pady=(0, 6))
        card.grid_columnconfigure(0, weight=1)

        self._status_label = ctk.CTkLabel(
            card, text="Ready — paste URL above",
            font=ctk.CTkFont(size=12), text_color="gray",
        )
        self._status_label.grid(row=0, column=0, columnspan=2, sticky="w", padx=16, pady=(10, 4))

        self._progress_bar = ctk.CTkProgressBar(card, height=12, corner_radius=6)
        self._progress_bar.grid(row=1, column=0, columnspan=2, sticky="ew", padx=16, pady=(0, 4))
        self._progress_bar.set(0)

        stats_row = ctk.CTkFrame(card, fg_color="transparent")
        stats_row.grid(row=2, column=0, sticky="ew", padx=16, pady=(0, 10))

        self._pct_label = ctk.CTkLabel(stats_row, text="0%", font=ctk.CTkFont(size=12, weight="bold"))
        self._pct_label.pack(side="left")

        self._speed_label = ctk.CTkLabel(stats_row, text="", text_color="gray", font=ctk.CTkFont(size=11))
        self._speed_label.pack(side="left", padx=12)

        self._eta_label = ctk.CTkLabel(stats_row, text="", text_color="gray", font=ctk.CTkFont(size=11))
        self._eta_label.pack(side="left")

        self._cancel_btn = ctk.CTkButton(
            card, text="⛔ Cancel", width=80, height=28,
            fg_color=DANGER, hover_color="#dc2626",
            command=self._cancel_download, state="disabled",
            font=ctk.CTkFont(size=11)
        )
        self._cancel_btn.grid(row=2, column=1, padx=16, pady=(0, 10))

    def _build_queue(self, parent):
        card = self._card_in(parent, row=2, col=0, pady=0)
        card.grid_columnconfigure(0, weight=1)
        card.grid_rowconfigure(1, weight=1) # expand queue frame

        hdr = ctk.CTkFrame(card, fg_color="transparent")
        hdr.grid(row=0, column=0, sticky="ew", padx=12, pady=(10, 4))
        hdr.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            hdr, text="Download Queue", font=ctk.CTkFont(size=13, weight="bold")
        ).grid(row=0, column=0, sticky="w")

        ctk.CTkButton(
            hdr, text="▶️ Start", width=70, height=28,
            fg_color=SUCCESS, hover_color="#16a34a",
            command=self._start_queue, font=ctk.CTkFont(size=11)
        ).grid(row=0, column=1, padx=(8, 0))

        self._queue_frame = ctk.CTkScrollableFrame(card, corner_radius=8)
        self._queue_frame.grid(row=1, column=0, sticky="nsew", padx=12, pady=(0, 12))
        self._queue_frame.grid_columnconfigure(0, weight=1)

        self._queue_empty_label = ctk.CTkLabel(
            self._queue_frame, text="Queue is empty", text_color="gray",
            font=ctk.CTkFont(size=11)
        )
        self._queue_empty_label.pack(pady=10)

    def _build_options(self, parent):
        opts_card = self._card_in(parent, row=0, col=0, pady=0)
        opts_card.grid_columnconfigure(0, weight=1)
        
        ctk.CTkLabel(
            opts_card, text="Download Options",
            font=ctk.CTkFont(size=14, weight="bold"),
        ).grid(row=0, column=0, columnspan=2, sticky="w", padx=16, pady=(16, 12))

        # Quality dropdown
        ctk.CTkLabel(opts_card, text="Quality / Format", font=ctk.CTkFont(size=12)).grid(
            row=1, column=0, sticky="w", padx=16, pady=(0, 2)
        )
        self._quality_var = ctk.StringVar(value="Fetch a URL first")
        self._quality_menu = ctk.CTkOptionMenu(
            opts_card, variable=self._quality_var,
            values=["Fetch a URL first"], height=36, state="disabled",
        )
        self._quality_menu.grid(row=2, column=0, columnspan=2, sticky="ew", padx=16, pady=(0, 12))

        # Download type
        ctk.CTkLabel(opts_card, text="Download Type", font=ctk.CTkFont(size=12)).grid(
            row=3, column=0, sticky="w", padx=16, pady=(0, 2)
        )
        self._dl_type_var = ctk.StringVar(value="Video")
        ctk.CTkSegmentedButton(
            opts_card, values=["Video", "Audio Only (MP3)"],
            variable=self._dl_type_var, command=self._on_type_change,
        ).grid(row=4, column=0, columnspan=2, sticky="ew", padx=16, pady=(0, 16))

        # Switches area
        switches_frame = ctk.CTkFrame(opts_card, fg_color="transparent")
        switches_frame.grid(row=5, column=0, columnspan=2, sticky="ew", padx=16, pady=(0, 16))
        
        self._playlist_var = ctk.BooleanVar(value=False)
        self._playlist_switch = ctk.CTkSwitch(
            switches_frame, text="🎵 Playlist Mode", variable=self._playlist_var,
        )
        self._playlist_switch.pack(anchor="w", pady=(0, 8))

        self._subs_var = ctk.BooleanVar(value=self._settings.get("download_subtitles", False))
        ctk.CTkSwitch(
            switches_frame, text="📝 Download Subtitles (EN & AR)", variable=self._subs_var,
        ).pack(anchor="w")

        # Dynamic spacer
        opts_card.grid_rowconfigure(6, weight=1)

        # Action Buttons
        self._queue_btn = ctk.CTkButton(
            opts_card, text="➕ Add to Queue", height=40,
            fg_color=PURPLE, hover_color=PURPLE_HOVER,
            command=self._add_to_queue, font=ctk.CTkFont(size=14, weight="bold")
        )
        self._queue_btn.grid(row=7, column=0, columnspan=2, sticky="ew", padx=16, pady=(0, 12))

        self._dl_btn = ctk.CTkButton(
            opts_card, text="⬇️  Download Now", height=54,
            font=ctk.CTkFont(size=16, weight="bold"),
            fg_color=SUCCESS, hover_color="#16a34a",
            command=self._start_download,
        )
        self._dl_btn.grid(row=8, column=0, columnspan=2, sticky="ew", padx=16, pady=(0, 16))

    def _build_status_bar(self):
        bar = ctk.CTkFrame(self, corner_radius=0, height=26, fg_color=("gray85", "gray12"))
        bar.grid(row=5, column=0, sticky="ew")
        bar.grid_columnconfigure(0, weight=1)
        bar.grid_propagate(False)

        self._ffmpeg_status = ctk.CTkLabel(
            bar, text="", font=ctk.CTkFont(size=10), text_color="gray"
        )
        self._ffmpeg_status.grid(row=0, column=0, sticky="w", padx=12)

        self._version_label = ctk.CTkLabel(
            bar, text="v1.0.0 | Henedy Downloader | 📞 01025272689",
            font=ctk.CTkFont(size=10), text_color="gray"
        )
        self._version_label.grid(row=0, column=1, sticky="e", padx=12)

    # ── Card helpers ──────────────────────────

    def _card(self, row, padx=12, pady=8):
        frame = ctk.CTkFrame(self, corner_radius=14)
        frame.grid(row=row, column=0, sticky="ew", padx=padx, pady=pady)
        frame.grid_columnconfigure(0, weight=1)
        return frame

    def _card_in(self, parent, row, col, padx=0, pady=0):
        frame = ctk.CTkFrame(parent, corner_radius=14)
        frame.grid(row=row, column=col, sticky="nsew", padx=padx, pady=pady)
        return frame

    # ── ffmpeg check ──────────────────────────

    def _check_ffmpeg(self):
        path = find_ffmpeg()
        if path:
            self._ffmpeg_status.configure(text=f"✅ ffmpeg: {path}", text_color="#22c55e")
        else:
            self._ffmpeg_status.configure(
                text="⚠️ ffmpeg not found — audio conversion disabled. Go to Settings to fix.",
                text_color=WARNING,
            )

    # ── Events & bindings ─────────────────────

    def _bind_events(self):
        self.bind("<FocusIn>", self._on_focus)
        self._url_entry.bind("<Return>", lambda _: self._fetch_info())

    def _on_focus(self, event):
        if self._settings.get("auto_paste") and not self._url_var.get().strip():
            try:
                clip = self.clipboard_get()
                if clip.startswith("http"):
                    self._url_var.set(clip)
            except Exception:
                pass

    # ── URL Helpers ───────────────────────────

    def _paste_url(self):
        try:
            clip = self.clipboard_get()
            self._url_var.set(clip.strip())
        except Exception:
            pass

    def _browse_dir(self):
        d = filedialog.askdirectory(initialdir=self._dir_var.get())
        if d:
            self._dir_var.set(d)

    # ── Fetch Info ────────────────────────────

    def _fetch_info(self):
        url = self._url_var.get().strip()
        if not is_valid_url(url):
            self._set_status("⚠️ Please enter a valid URL.", color=WARNING)
            return

        self._reset_ui()
        self._set_status("🔍 Fetching video information…", color=ACCENT)
        self._fetch_btn.configure(state="disabled", text="Fetching…")

        extract_playlist = self._fetch_mode_var.get() == "Full Playlist"
        thread = threading.Thread(target=self._do_fetch, args=(url, extract_playlist), daemon=True)
        thread.start()

    def _do_fetch(self, url, extract_playlist=False):
        try:
            info = fetch_formats(url, extract_playlist=extract_playlist)
            self.after(0, self._on_fetch_success, info, url)
        except Exception as e:
            self.after(0, self._on_fetch_error, str(e))

    def _on_fetch_success(self, info: dict, url: str):
        self._video_info = info
        self._is_playlist = info.get("is_playlist", False)
        self._fetch_btn.configure(state="normal", text="🔍 Fetch Info")

        # Update title & meta
        title = info.get("title", "Unknown")
        short_title = (title[:40] + "…") if len(title) > 40 else title
        self._video_title_label.configure(text=short_title)

        duration = info.get("duration")
        uploader = info.get("uploader", "")
        meta = []
        if uploader:
            meta.append(f"👤 {uploader}")
        if duration:
            meta.append(f"⏱ {format_duration(duration)}")
        self._video_meta_label.configure(text="  ".join(meta))

        if self._is_playlist:
            count = len(info.get("entries", []))
            self._set_status(f"✅ Playlist detected: {count} videos — enable Playlist Mode below.", color=SUCCESS)
            self._playlist_switch.select()
            self._quality_menu.configure(values=["Playlist (best quality)"], state="disabled")
            self._quality_var.set("Playlist (best quality)")
        else:
            formats = info.get("formats", [])
            self._formats = formats
            labels = [f["label"] for f in formats]
            self._quality_menu.configure(values=labels if labels else ["Best Available"], state="normal")
            self._quality_var.set(labels[0] if labels else "Best Available")
            self._set_status(f"✅ Found {len(formats)} quality options. Ready to download.", color=SUCCESS)

        # Load thumbnail async
        thumb_url = info.get("thumbnail")
        if thumb_url:
            threading.Thread(target=self._load_thumbnail, args=(thumb_url,), daemon=True).start()

    def _on_fetch_error(self, msg: str):
        self._fetch_btn.configure(state="normal", text="🔍 Fetch Info")
        self._set_status(f"❌ {msg[:200]}", color=DANGER)

    def _load_thumbnail(self, url: str):
        try:
            resp = requests.get(url, timeout=10)
            img = Image.open(io.BytesIO(resp.content))
            img.thumbnail((200, 130), Image.LANCZOS)
            ctk_img = ctk.CTkImage(light_image=img, dark_image=img, size=img.size)
            self._thumbnail_image = ctk_img  # keep ref
            self.after(0, lambda: self._thumb_label.configure(image=ctk_img, text=""))
        except Exception as e:
            logger.warning(f"Thumbnail load failed: {e}")

    # ── Download controls ─────────────────────

    def _on_type_change(self, value):
        if value == "Audio Only (MP3)":
            self._quality_menu.configure(state="disabled")
        else:
            if self._formats and not self._is_playlist:
                self._quality_menu.configure(state="normal")

    def _get_selected_format_id(self) -> str:
        selected_label = self._quality_var.get()
        for fmt in self._formats:
            if fmt["label"] == selected_label:
                if fmt.get("type") == "audio":
                    return "bestaudio/best"
                return f'{fmt["id"]}+bestaudio/best'
        return self._settings.get("default_quality", "bestvideo+bestaudio/best")

    def _start_download(self):
        url = self._url_var.get().strip()
        if not is_valid_url(url):
            self._set_status("⚠️ Enter a valid URL first.", color=WARNING)
            return
        if self._downloader.is_running():
            self._set_status("⚠️ A download is already in progress.", color=WARNING)
            return

        audio_only = self._dl_type_var.get() == "Audio Only (MP3)"
        playlist_mode = self._playlist_var.get()
        output_dir = self._dir_var.get() or get_default_download_dir()
        Path(output_dir).mkdir(parents=True, exist_ok=True)

        self._dl_btn.configure(state="disabled")
        self._cancel_btn.configure(state="normal")
        self._progress_bar.set(0)
        self._pct_label.configure(text="0%")

        if playlist_mode:
            self._set_status("⏳ Starting playlist download…", color=ACCENT)
            self._downloader.download_playlist(
                url=url,
                output_dir=output_dir,
                audio_only=audio_only,
                preferred_ext=self._settings.get("preferred_ext", "mp4"),
                on_progress=self._on_progress,
                on_complete=self._on_complete,
                on_error=self._on_error,
            )
        else:
            format_id = self._get_selected_format_id()
            self._set_status("⏳ Starting download…", color=ACCENT)
            self._downloader.download(
                url=url,
                output_dir=output_dir,
                format_id=format_id,
                audio_only=audio_only,
                preferred_ext=self._settings.get("preferred_ext", "mp4"),
                speed_limit=self._settings.get("speed_limit") or None,
                download_subtitles=self._subs_var.get(),
                on_progress=self._on_progress,
                on_complete=self._on_complete,
                on_error=self._on_error,
                video_info=self._video_info,
            )

    def _cancel_download(self):
        self._downloader.cancel()
        self._cancel_btn.configure(state="disabled")
        self._set_status("⛔ Cancelling…", color=DANGER)

    # ── Progress callbacks (called from thread) ─

    def _on_progress(self, info: dict):
        self.after(0, self._update_progress_ui, info)

    def _update_progress_ui(self, info: dict):
        status = info.get("status", "")
        pct_float = info.get("percent_float", 0)
        pct_str = info.get("percent", "0%")
        speed = info.get("speed", "")
        eta = info.get("eta", "")

        self._progress_bar.set(pct_float / 100.0)
        self._pct_label.configure(text=pct_str)

        if status == "downloading":
            self._speed_label.configure(text=f"⚡ {speed}")
            self._eta_label.configure(text=f"⏱ ETA: {eta}")
            self._set_status("⬇️ Downloading…", color=ACCENT)
        elif status == "converting":
            self._set_status("🔄 Converting / merging…", color=PURPLE)
            self._speed_label.configure(text="")
            self._eta_label.configure(text="")

    def _on_complete(self, path: str):
        self.after(0, self._update_complete_ui, path)

    def _update_complete_ui(self, path: str):
        self._progress_bar.set(1.0)
        self._pct_label.configure(text="100%")
        self._dl_btn.configure(state="normal")
        self._cancel_btn.configure(state="disabled")
        self._speed_label.configure(text="")
        self._eta_label.configure(text="")
        short = Path(path).name if path else "output folder"
        self._set_status(f"✅ Done! Saved: {short}", color=SUCCESS)
        # Process queue if any
        self.after(500, self._process_queue)

    def _on_error(self, msg: str):
        self.after(0, self._update_error_ui, msg)

    def _update_error_ui(self, msg: str):
        self._dl_btn.configure(state="normal")
        self._cancel_btn.configure(state="disabled")
        self._set_status(msg, color=DANGER)

    # ── Queue ──────────────────────────────────

    def _add_to_queue(self):
        url = self._url_var.get().strip()
        if not is_valid_url(url):
            self._set_status("⚠️ Enter a valid URL to queue.", color=WARNING)
            return

        entry = {
            "url": url,
            "audio_only": self._dl_type_var.get() == "Audio Only (MP3)",
            "format_id": self._get_selected_format_id(),
            "title": self._video_info.get("title", url[:60]) if self._video_info else url[:60],
            "output_dir": self._dir_var.get(),
            "preferred_ext": self._settings.get("preferred_ext", "mp4"),
        }
        self._queue.append(entry)
        self._refresh_queue_ui()
        self._set_status(f"➕ Added to queue: {entry['title'][:50]}", color=PURPLE)

    def _refresh_queue_ui(self):
        for w in self._queue_frame.winfo_children():
            w.destroy()

        if not self._queue:
            ctk.CTkLabel(
                self._queue_frame, text="Queue is empty", text_color="gray",
                font=ctk.CTkFont(size=11),
            ).pack(pady=10)
            return

        for i, item in enumerate(self._queue):
            row_frame = ctk.CTkFrame(
                self._queue_frame,
                fg_color=("gray90", "gray18"),
                corner_radius=6,
                height=32,
            )
            row_frame.pack(fill="x", padx=4, pady=2)
            row_frame.pack_propagate(False)
            row_frame.grid_columnconfigure(0, weight=1)

            label = f"{'🎵' if item['audio_only'] else '🎬'} {item['title'][:55]}"
            ctk.CTkLabel(row_frame, text=label, font=ctk.CTkFont(size=11)).pack(
                side="left", padx=8
            )
            ctk.CTkButton(
                row_frame, text="✕", width=26, height=24,
                fg_color=DANGER, hover_color="#dc2626",
                command=lambda idx=i: self._remove_queue_item(idx),
            ).pack(side="right", padx=6)

    def _remove_queue_item(self, idx: int):
        if 0 <= idx < len(self._queue):
            self._queue.pop(idx)
            self._refresh_queue_ui()

    def _start_queue(self):
        if not self._queue:
            self._set_status("Queue is empty.", color=WARNING)
            return
        if self._downloader.is_running():
            self._set_status("A download is already running; wait for it to finish.", color=WARNING)
            return
        self._process_queue()

    def _process_queue(self):
        if not self._queue or self._downloader.is_running():
            return
        item = self._queue.pop(0)
        self._refresh_queue_ui()
        output_dir = item.get("output_dir") or get_default_download_dir()
        Path(output_dir).mkdir(parents=True, exist_ok=True)

        self._dl_btn.configure(state="disabled")
        self._cancel_btn.configure(state="normal")
        self._progress_bar.set(0)
        self._set_status(f"⏳ Queue: downloading {item['title'][:50]}…", color=ACCENT)

        self._downloader.download(
            url=item["url"],
            output_dir=output_dir,
            format_id=item["format_id"],
            audio_only=item["audio_only"],
            preferred_ext=item.get("preferred_ext", "mp4"),
            speed_limit=self._settings.get("speed_limit") or None,
            download_subtitles=self._subs_var.get(),
            on_progress=self._on_progress,
            on_complete=self._on_complete,
            on_error=self._on_error,
        )

    # ── Settings / History ────────────────────

    def _open_settings(self):
        SettingsDialog(self, self._settings, on_save=self._on_settings_saved)

    def _on_settings_saved(self, new_settings: dict):
        self._settings = new_settings
        self._apply_theme()
        self._check_ffmpeg()
        self._dir_var.set(new_settings.get("download_dir", get_default_download_dir()))

    def _open_history(self):
        HistoryWindow(self)

    # ── Theme toggle ──────────────────────────

    def _toggle_theme(self):
        theme = self._theme_switch.get()
        ctk.set_appearance_mode(theme)
        self._settings["theme"] = theme
        save_settings(self._settings)

    # ── Utility ───────────────────────────────

    def _set_status(self, text: str, color: str = "gray"):
        self._status_label.configure(text=text, text_color=color)

    def _reset_ui(self):
        self._video_info = None
        self._formats = []
        self._is_playlist = False
        self._thumbnail_image = None
        self._thumb_label.configure(image=None, text="🎬\n\nFetching…")
        self._video_title_label.configure(text="")
        self._video_meta_label.configure(text="")
        self._quality_menu.configure(values=["Fetching…"], state="disabled")
        self._quality_var.set("Fetching…")
        self._progress_bar.set(0)
        self._pct_label.configure(text="0%")
        self._speed_label.configure(text="")
        self._eta_label.configure(text="")
