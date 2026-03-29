"""
gui/history.py
--------------
Download History viewer — shows past downloads with open/delete actions.
"""

import os
import subprocess
import sys
import logging
from pathlib import Path

import customtkinter as ctk

from core.downloader import get_history, delete_history_item, clear_history
from utils.helpers import format_size, format_duration

logger = logging.getLogger("video_downloader.history")


class HistoryWindow(ctk.CTkToplevel):
    """Popup window showing download history."""

    def __init__(self, parent):
        super().__init__(parent)
        self.title("📋 Download History")
        self.geometry("820x560")
        self.resizable(True, True)
        self.grab_set()

        self._build_ui()
        self._load_history()

    # ── UI ────────────────────────────────────

    def _build_ui(self):
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)

        # Header
        header = ctk.CTkFrame(self, fg_color="transparent")
        header.grid(row=0, column=0, sticky="ew", padx=16, pady=(16, 8))
        header.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            header, text="Download History",
            font=ctk.CTkFont(size=20, weight="bold")
        ).grid(row=0, column=0, sticky="w")

        ctk.CTkButton(
            header, text="🗑️ Clear All", width=110, height=32,
            fg_color="#ef4444", hover_color="#dc2626",
            command=self._clear_all,
        ).grid(row=0, column=1, padx=(8, 0))

        # Scrollable list
        self._scroll = ctk.CTkScrollableFrame(self, corner_radius=12)
        self._scroll.grid(row=1, column=0, sticky="nsew", padx=12, pady=(0, 12))
        self._scroll.grid_columnconfigure(0, weight=1)

        # Column headers
        self._header_row()

    def _header_row(self):
        hdr = ctk.CTkFrame(self._scroll, fg_color=("gray85", "gray20"), corner_radius=8)
        hdr.grid(row=0, column=0, sticky="ew", padx=4, pady=(0, 4))
        hdr.grid_columnconfigure(0, weight=3)
        hdr.grid_columnconfigure(1, weight=2)
        hdr.grid_columnconfigure(2, weight=1)
        hdr.grid_columnconfigure(3, weight=1)
        hdr.grid_columnconfigure(4, weight=1)

        for col, text in enumerate(["Title", "Date", "Size", "Duration", "Actions"]):
            ctk.CTkLabel(
                hdr, text=text,
                font=ctk.CTkFont(size=11, weight="bold"),
                text_color=("gray40", "gray60"),
            ).grid(row=0, column=col, padx=10, pady=6, sticky="w")

    def _load_history(self):
        # Remove old rows (keep header row 0)
        for widget in self._scroll.winfo_children():
            if int(widget.grid_info().get("row", 0)) > 0:
                widget.destroy()

        rows = get_history()
        if not rows:
            ctk.CTkLabel(
                self._scroll,
                text="No downloads yet.",
                text_color="gray",
                font=ctk.CTkFont(size=14),
            ).grid(row=1, column=0, pady=40)
            return

        for i, row in enumerate(rows):
            item_id, title, url, filepath, size, duration, thumbnail, platform, added_at = row
            self._render_row(i + 1, item_id, title, url, filepath, size, duration, added_at)

    def _render_row(self, row_num, item_id, title, url, filepath, size, duration, added_at):
        bg = ("gray92", "gray17") if row_num % 2 == 0 else ("gray95", "gray15")
        frame = ctk.CTkFrame(self._scroll, fg_color=bg, corner_radius=8)
        frame.grid(row=row_num, column=0, sticky="ew", padx=4, pady=2)
        frame.grid_columnconfigure(0, weight=3)
        frame.grid_columnconfigure(1, weight=2)
        frame.grid_columnconfigure(2, weight=1)
        frame.grid_columnconfigure(3, weight=1)
        frame.grid_columnconfigure(4, weight=1)

        # Title
        short_title = (title[:45] + "…") if title and len(title) > 45 else (title or "Unknown")
        ctk.CTkLabel(
            frame, text=short_title,
            font=ctk.CTkFont(size=12),
            anchor="w",
        ).grid(row=0, column=0, padx=10, pady=8, sticky="w")

        # Date
        date_str = added_at[:10] if added_at else "—"
        ctk.CTkLabel(frame, text=date_str, font=ctk.CTkFont(size=11), text_color="gray").grid(
            row=0, column=1, padx=10, pady=8, sticky="w"
        )

        # Size
        ctk.CTkLabel(frame, text=format_size(size) if size else "—", font=ctk.CTkFont(size=11)).grid(
            row=0, column=2, padx=10, pady=8, sticky="w"
        )

        # Duration
        ctk.CTkLabel(
            frame, text=format_duration(duration) if duration else "—",
            font=ctk.CTkFont(size=11)
        ).grid(row=0, column=3, padx=10, pady=8, sticky="w")

        # Action buttons
        btn_frame = ctk.CTkFrame(frame, fg_color="transparent")
        btn_frame.grid(row=0, column=4, padx=8, pady=4)

        file_exists = filepath and Path(filepath).exists()

        ctk.CTkButton(
            btn_frame, text="📂", width=32, height=28,
            command=lambda p=filepath: self._open_folder(p),
            state="normal" if file_exists else "disabled",
            fg_color="#3b82f6", hover_color="#2563eb",
        ).pack(side="left", padx=2)

        ctk.CTkButton(
            btn_frame, text="🗑️", width=32, height=28,
            command=lambda iid=item_id: self._delete_item(iid),
            fg_color="#ef4444", hover_color="#dc2626",
        ).pack(side="left", padx=2)

    # ── Actions ───────────────────────────────

    def _open_folder(self, filepath: str):
        """Reveal the file in the OS file manager."""
        try:
            path = Path(filepath)
            if sys.platform == "win32":
                subprocess.run(["explorer", "/select,", str(path)])
            elif sys.platform == "darwin":
                subprocess.run(["open", "-R", str(path)])
            else:
                subprocess.run(["xdg-open", str(path.parent)])
        except Exception as e:
            logger.error(f"Could not open folder: {e}")

    def _delete_item(self, item_id: int):
        delete_history_item(item_id)
        self._load_history()

    def _clear_all(self):
        dialog = ctk.CTkInputDialog(
            text="Type 'yes' to confirm clearing all history:",
            title="Clear History"
        )
        answer = dialog.get_input()
        if answer and answer.strip().lower() == "yes":
            clear_history()
            self._load_history()
