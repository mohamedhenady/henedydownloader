# Universal Video Downloader

A professional, cross-platform desktop application to download videos from **YouTube, TikTok, Instagram, Facebook, Twitter, Vimeo, and 1000+ more platforms** using `yt-dlp`.

---

## ✨ Features

| Feature | Details |
|---|---|
| **Multi-platform** | YouTube, TikTok, Instagram, Facebook, Twitter, Vimeo, Twitch, Reddit… |
| **Quality selector** | 4K, 1080p, 720p, 480p, or Audio-Only after format fetch |
| **Playlist support** | Download entire YouTube playlists into a named folder |
| **Audio extraction** | MP3 320kbps with embedded cover art |
| **Progress tracking** | Real-time %, speed (MB/s), and ETA |
| **Download queue** | Queue multiple URLs and process sequentially |
| **History viewer** | SQLite-backed download log with reveal-in-folder |
| **Thumbnail preview** | See video thumbnail before downloading |
| **Subtitle download** | EN & AR subtitles (optional) |
| **Speed limiter** | Cap download speed (e.g. `2M` = 2 MB/s) |
| **Resume downloads** | Incomplete downloads are automatically resumed |
| **Dark / Light theme** | Toggle in the top-right corner |
| **ffmpeg auto-download** | Built-in Windows ffmpeg downloader in Settings |
| **RTL friendly** | Arabic text renders correctly in labels |

---

## 🚀 Installation

### Prerequisites

- **Python 3.10+** — [python.org](https://python.org)
- **ffmpeg** — Required for audio conversion and video merging

### Option A — Use system ffmpeg

```bash
# Windows (via winget)
winget install --id=Gyan.FFmpeg

# macOS
brew install ffmpeg

# Ubuntu/Debian
sudo apt install ffmpeg
```

### Option B — Auto-download ffmpeg (Windows)

Launch the app, open **Settings ⚙️**, and click **"Auto-Download ffmpeg"**.

---

### Install Python dependencies

```bash
cd video_downloader
pip install -r requirements.txt
```

### Run the application

```bash
python main.py
```

---

## 📁 Project Structure

```
video_downloader/
├── main.py              # Entry point
├── requirements.txt     # Python dependencies
├── build.py             # PyInstaller packaging script
├── gui/
│   ├── main_window.py   # Main GUI
│   ├── settings.py      # Settings dialog
│   └── history.py       # History viewer
├── core/
│   ├── downloader.py    # yt-dlp wrapper + history DB
│   └── converter.py     # ffmpeg helpers
├── utils/
│   └── helpers.py       # URL validation, formatting, disk utils
└── assets/              # Icons
```

---

## 📦 Build Executable (Windows)

```bash
pip install pyinstaller
python build.py
```

Output is placed in `dist/UniversalVideoDownloader/`.

---

## 🔧 Settings

| Setting | Default | Description |
|---|---|---|
| Download Directory | `~/Downloads` | Where files are saved |
| Default Quality | Best Available | Pre-selected quality |
| Preferred Format | mp4 | Output container |
| Speed Limit | Unlimited | e.g. `2M`, `500K` |
| Subtitles | Off | EN & AR subtitles |
| Auto-Paste | On | Paste URL from clipboard on focus |
| Theme | Dark | Dark / Light / System |

---

## 🛠 Troubleshooting

| Problem | Fix |
|---|---|
| `ffmpeg not found` | Install ffmpeg or use the auto-download in Settings |
| `Video not available` | Content may be geo-restricted or deleted |
| `No formats found` | The site may require login or is unsupported |
| Download stuck at merging | Ensure ffmpeg is on PATH |
| `customtkinter` import error | Run `pip install -r requirements.txt` |

---

## 📋 Dependencies

```
yt-dlp>=2024.3.10
customtkinter>=5.2.0
Pillow>=10.4.0
packaging
requests
```

---

## 📝 License

MIT — free to use, modify, and distribute.
