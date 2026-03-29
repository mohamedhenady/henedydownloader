package main

import (
	"archive/zip"
	"fmt"
	"io"
	"net/http"
	"os"
	"os/exec"
	"path/filepath"
	"runtime"
	"strings"
)

const ffmpegWinURL = "https://github.com/BtbN/FFmpeg-Builds/releases/download/latest/ffmpeg-master-latest-win64-gpl.zip"

func ffmpegLocalDir() string {
	dir := filepath.Join(appDataDir(), "ffmpeg")
	_ = os.MkdirAll(dir, 0o755)
	return dir
}

func ffmpegBinaryName() string {
	if runtime.GOOS == "windows" {
		return "ffmpeg.exe"
	}
	return "ffmpeg"
}

func findFFmpeg() (string, bool) {
	if exePath, err := os.Executable(); err == nil {
		nearExe := filepath.Join(filepath.Dir(exePath), ffmpegBinaryName())
		if _, statErr := os.Stat(nearExe); statErr == nil {
			return nearExe, true
		}
	}

	if onPath, err := exec.LookPath("ffmpeg"); err == nil {
		return onPath, true
	}
	local := filepath.Join(ffmpegLocalDir(), ffmpegBinaryName())
	if _, err := os.Stat(local); err == nil {
		return local, true
	}
	return "", false
}

func ffmpegVersion() string {
	bin, ok := findFFmpeg()
	if !ok {
		return "Not found"
	}
	cmd := exec.Command(bin, "-version")
	out, err := cmd.Output()
	if err != nil {
		return "Error: " + err.Error()
	}
	lines := strings.Split(string(out), "\n")
	if len(lines) == 0 {
		return "Unknown version"
	}
	return strings.TrimSpace(lines[0])
}

func downloadFFmpegWindows(onProgress func(string), onComplete func(string), onError func(error)) {
	go func() {
		if runtime.GOOS != "windows" {
			if onError != nil {
				onError(fmt.Errorf("auto-download is only available on Windows"))
			}
			return
		}

		dir := ffmpegLocalDir()
		zipPath := filepath.Join(dir, "ffmpeg.zip")
		binPath := filepath.Join(dir, "ffmpeg.exe")

		if onProgress != nil {
			onProgress("Downloading ffmpeg...")
		}

		resp, err := http.Get(ffmpegWinURL)
		if err != nil {
			if onError != nil {
				onError(err)
			}
			return
		}
		defer resp.Body.Close()

		if resp.StatusCode < 200 || resp.StatusCode > 299 {
			if onError != nil {
				onError(fmt.Errorf("download failed with status %s", resp.Status))
			}
			return
		}

		outFile, err := os.Create(zipPath)
		if err != nil {
			if onError != nil {
				onError(err)
			}
			return
		}

		total := resp.ContentLength
		var written int64
		buffer := make([]byte, 32*1024)
		for {
			n, readErr := resp.Body.Read(buffer)
			if n > 0 {
				w, writeErr := outFile.Write(buffer[:n])
				if writeErr != nil {
					_ = outFile.Close()
					if onError != nil {
						onError(writeErr)
					}
					return
				}
				written += int64(w)
				if total > 0 && onProgress != nil {
					pct := float64(written) / float64(total) * 100
					onProgress(fmt.Sprintf("Downloading ffmpeg... %.0f%%", pct))
				}
			}
			if readErr == io.EOF {
				break
			}
			if readErr != nil {
				_ = outFile.Close()
				if onError != nil {
					onError(readErr)
				}
				return
			}
		}
		_ = outFile.Close()

		if onProgress != nil {
			onProgress("Extracting ffmpeg...")
		}

		archive, err := zip.OpenReader(zipPath)
		if err != nil {
			if onError != nil {
				onError(err)
			}
			return
		}
		defer archive.Close()

		var extracted bool
		for _, f := range archive.File {
			name := strings.ReplaceAll(f.Name, "\\", "/")
			if !strings.HasSuffix(strings.ToLower(name), "/bin/ffmpeg.exe") {
				continue
			}

			rc, err := f.Open()
			if err != nil {
				if onError != nil {
					onError(err)
				}
				return
			}

			target, err := os.Create(binPath)
			if err != nil {
				_ = rc.Close()
				if onError != nil {
					onError(err)
				}
				return
			}

			_, copyErr := io.Copy(target, rc)
			_ = target.Close()
			_ = rc.Close()
			if copyErr != nil {
				if onError != nil {
					onError(copyErr)
				}
				return
			}

			extracted = true
			break
		}

		_ = os.Remove(zipPath)

		if !extracted {
			if onError != nil {
				onError(fmt.Errorf("ffmpeg.exe not found in downloaded archive"))
			}
			return
		}

		if onComplete != nil {
			onComplete(binPath)
		}
	}()
}
