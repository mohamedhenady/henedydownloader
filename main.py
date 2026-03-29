"""
main.py
-------
Entry point for Universal Video Downloader.
Initialises logging, checks dependencies, and launches the GUI.
"""

import sys
import logging
from pathlib import Path

# ── Ensure project root is on sys.path ──────
ROOT = Path(__file__).parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from utils.helpers import setup_logging


def main():
    # 1. Logging
    log_dir = Path.home() / ".video_downloader"
    log_dir.mkdir(parents=True, exist_ok=True)
    logger = setup_logging(str(log_dir / "app.log"))
    logger.info("=" * 60)
    logger.info("Universal Video Downloader starting…")

    # 2. Dependency check
    try:
        import customtkinter  # noqa: F401
    except ImportError:
        print(
            "ERROR: customtkinter is not installed.\n"
            "Run:  pip install -r requirements.txt"
        )
        sys.exit(1)

    try:
        import yt_dlp  # noqa: F401
    except ImportError:
        print(
            "ERROR: yt-dlp is not installed.\n"
            "Run:  pip install -r requirements.txt"
        )
        sys.exit(1)

    # 3. Launch GUI
    from gui.main_window import MainWindow

    app = MainWindow()
    logger.info("GUI initialised — entering main loop")
    app.mainloop()
    logger.info("Universal Video Downloader exited.")


if __name__ == "__main__":
    main()
