package main

import (
	"fmt"
	"net/url"
	"os"
	"os/exec"
	"path/filepath"
	"regexp"
	"runtime"
	"strings"
	"unicode/utf8"
)

var invalidFilenameChars = regexp.MustCompile(`[\\/:*?"<>|]`)
var ansiPattern = regexp.MustCompile(`\x1b\[[0-9;]*[a-zA-Z]`)

func appDataDir() string {
	home, err := os.UserHomeDir()
	if err != nil {
		return "."
	}
	dir := filepath.Join(home, ".video_downloader")
	_ = os.MkdirAll(dir, 0o755)
	return dir
}

func defaultDownloadDir() string {
	home, err := os.UserHomeDir()
	if err != nil {
		return "."
	}
	downloads := filepath.Join(home, "Downloads")
	_ = os.MkdirAll(downloads, 0o755)
	return downloads
}

func isValidURL(raw string) bool {
	u, err := url.Parse(strings.TrimSpace(raw))
	if err != nil {
		return false
	}
	if u.Scheme != "http" && u.Scheme != "https" {
		return false
	}
	return u.Host != ""
}

func isPlaylistURL(raw string) bool {
	l := strings.ToLower(raw)
	return strings.Contains(l, "list=") && strings.Contains(l, "youtube")
}

func sanitizeFilename(name string) string {
	clean := invalidFilenameChars.ReplaceAllString(name, "_")
	clean = strings.Trim(clean, ". ")
	if utf8.RuneCountInString(clean) > 200 {
		r := []rune(clean)
		clean = string(r[:200])
	}
	if clean == "" {
		return "download"
	}
	return clean
}

func formatSize(numBytes int64) string {
	if numBytes <= 0 {
		return "Unknown"
	}
	v := float64(numBytes)
	units := []string{"B", "KB", "MB", "GB", "TB", "PB"}
	i := 0
	for v >= 1024 && i < len(units)-1 {
		v /= 1024
		i++
	}
	return fmt.Sprintf("%.1f %s", v, units[i])
}

func formatDuration(seconds int) string {
	if seconds <= 0 {
		return "0:00"
	}
	h := seconds / 3600
	m := (seconds % 3600) / 60
	s := seconds % 60
	if h > 0 {
		return fmt.Sprintf("%d:%02d:%02d", h, m, s)
	}
	return fmt.Sprintf("%d:%02d", m, s)
}

func cleanANSI(text string) string {
	return strings.TrimSpace(ansiPattern.ReplaceAllString(text, ""))
}

func truncate(text string, maxRunes int) string {
	r := []rune(text)
	if len(r) <= maxRunes {
		return text
	}
	if maxRunes <= 1 {
		return string(r[:maxRunes])
	}
	return string(r[:maxRunes-1]) + "..."
}

func openFolder(path string) error {
	if path == "" {
		return fmt.Errorf("empty path")
	}
	abs, err := filepath.Abs(path)
	if err != nil {
		abs = path
	}
	if _, statErr := os.Stat(abs); statErr != nil {
		return statErr
	}

	switch runtime.GOOS {
	case "windows":
		cmd := exec.Command("explorer", "/select,", abs)
		return cmd.Run()
	case "darwin":
		cmd := exec.Command("open", "-R", abs)
		return cmd.Run()
	default:
		dir := filepath.Dir(abs)
		cmd := exec.Command("xdg-open", dir)
		return cmd.Run()
	}
}

