"""
build.py
--------
PyInstaller build script for Universal Video Downloader.
Produces a single-folder distribution in dist/VideoDownloader/

Usage:
    pip install pyinstaller
    python build.py
"""

import subprocess
import sys
import shutil
from pathlib import Path

APP_NAME    = "UniversalVideoDownloader"
MAIN_SCRIPT = "main.py"
ICON_FILE   = "assets/icon.ico"

ROOT = Path(__file__).parent


def build():
    print("=" * 60)
    print(f"Building {APP_NAME} …")
    print("=" * 60)

    # Clean previous builds
    for d in ("build", "dist"):
        target = ROOT / d
        if target.exists():
            shutil.rmtree(target)
            print(f"Removed {target}")

    # Collect hidden imports
    hidden_imports = [
        "yt_dlp",
        "customtkinter",
        "PIL",
        "PIL.Image",
        "PIL.ImageTk",
        "requests",
        "packaging",
    ]

    # Build command
    cmd = [
        sys.executable, "-m", "PyInstaller",
        "--noconfirm",
        "--onedir",
        f"--name={APP_NAME}",
        "--windowed",          # No console window
        "--clean",
    ]

    # Icon (optional)
    icon_path = ROOT / ICON_FILE
    if icon_path.exists():
        cmd += [f"--icon={icon_path}"]

    # Hidden imports
    for hi in hidden_imports:
        cmd += [f"--hidden-import={hi}"]

    # Data files
    cmd += [
        "--add-data", f"assets{';' if sys.platform == 'win32' else ':'}assets",
        "--add-data", f"gui{';' if sys.platform == 'win32' else ':'}gui",
        "--add-data", f"core{';' if sys.platform == 'win32' else ':'}core",
        "--add-data", f"utils{';' if sys.platform == 'win32' else ':'}utils",
    ]

    cmd.append(MAIN_SCRIPT)

    print("Running PyInstaller …")
    result = subprocess.run(cmd, cwd=ROOT)

    if result.returncode == 0:
        dist_path = ROOT / "dist" / APP_NAME
        print("\n" + "=" * 60)
        print(f"✅ Build successful!")
        print(f"   Output: {dist_path}")
        print("=" * 60)
    else:
        print("\n❌ Build FAILED. Check the output above.")
        sys.exit(result.returncode)


if __name__ == "__main__":
    build()
