package main

import (
	"encoding/json"
	"fmt"
	"os"
	"path/filepath"
	"strings"
)

type Settings struct {
	DownloadDir       string `json:"download_dir"`
	DefaultQuality    string `json:"default_quality"`
	PreferredExt      string `json:"preferred_ext"`
	SpeedLimit        string `json:"speed_limit"`
	DownloadSubtitles bool   `json:"download_subtitles"`
	Theme             string `json:"theme"`
	AutoPaste         bool   `json:"auto_paste"`
}

func defaultSettings() Settings {
	return Settings{
		DownloadDir:       defaultDownloadDir(),
		DefaultQuality:    "bestvideo+bestaudio/best",
		PreferredExt:      "mp4",
		SpeedLimit:        "",
		DownloadSubtitles: false,
		Theme:             "dark",
		AutoPaste:         true,
	}
}

func settingsFilePath() string {
	return filepath.Join(appDataDir(), "settings.json")
}

func loadSettings() (Settings, error) {
	defaults := defaultSettings()
	path := settingsFilePath()

	raw, err := os.ReadFile(path)
	if err != nil {
		if os.IsNotExist(err) {
			return defaults, nil
		}
		return defaults, err
	}

	var loaded Settings
	if err := json.Unmarshal(raw, &loaded); err != nil {
		return defaults, err
	}

	merged := defaults
	if strings.TrimSpace(loaded.DownloadDir) != "" {
		merged.DownloadDir = loaded.DownloadDir
	}
	if strings.TrimSpace(loaded.DefaultQuality) != "" {
		merged.DefaultQuality = loaded.DefaultQuality
	}
	if strings.TrimSpace(loaded.PreferredExt) != "" {
		merged.PreferredExt = loaded.PreferredExt
	}
	merged.SpeedLimit = loaded.SpeedLimit
	merged.DownloadSubtitles = loaded.DownloadSubtitles
	if loaded.Theme == "light" || loaded.Theme == "dark" || loaded.Theme == "system" {
		merged.Theme = loaded.Theme
	}
	merged.AutoPaste = loaded.AutoPaste

	return merged, nil
}

func saveSettings(settings Settings) error {
	if strings.TrimSpace(settings.DownloadDir) == "" {
		return fmt.Errorf("download directory is required")
	}
	if settings.PreferredExt == "" {
		settings.PreferredExt = "mp4"
	}
	if settings.DefaultQuality == "" {
		settings.DefaultQuality = "bestvideo+bestaudio/best"
	}
	if settings.Theme == "" {
		settings.Theme = "dark"
	}
	if settings.Theme != "dark" && settings.Theme != "light" && settings.Theme != "system" {
		settings.Theme = "dark"
	}

	if err := os.MkdirAll(appDataDir(), 0o755); err != nil {
		return err
	}

	content, err := json.MarshalIndent(settings, "", "  ")
	if err != nil {
		return err
	}
	return os.WriteFile(settingsFilePath(), content, 0o644)
}
