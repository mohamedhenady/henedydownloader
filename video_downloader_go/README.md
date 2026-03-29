# Universal Video Downloader (Go)

Go conversion of the original Python project, created in a separate folder as requested.

## Features

- Fetch metadata and quality formats with `yt-dlp`
- Download single videos or whole playlists
- Audio-only extraction (MP3)
- Live progress, speed, ETA, and cancel support
- Download queue (sequential processing)
- Subtitle support (EN/AR)
- Speed limiter support (`2M`, `500K`, etc.)
- Resume support (`--continue`)
- Thumbnail preview
- Persistent settings (`~/.video_downloader/settings.json`)
- SQLite download history (`~/.video_downloader/history.db`)
- ffmpeg detection + Windows auto-download
- Dark / light / system theme selection

## New Project Layout

```text
video_downloader_go/
+-- main.go
+-- go.mod
+-- helpers.go
+-- settings.go
+-- ffmpeg.go
+-- history.go
+-- downloader.go
+-- ui.go
```

## Requirements

1. Go 1.22+
2. `yt-dlp` in PATH
3. `ffmpeg` in PATH (or use built-in Windows auto-download in Settings)

## Build & Run

```bash
cd video_downloader_go
go mod tidy
go run .
```

## Notes

- The Go app keeps the same persisted data path as the Python app (`~/.video_downloader`) so settings/history carry over.
- Download operations are executed by invoking `yt-dlp` via `os/exec`.
