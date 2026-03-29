package main

import (
	"log"
	"os"
	"path/filepath"

	"fyne.io/fyne/v2/app"
)

func main() {
	logPath := filepath.Join(appDataDir(), "app.log")
	logFile, err := os.OpenFile(logPath, os.O_CREATE|os.O_WRONLY|os.O_APPEND, 0o644)
	if err == nil {
		defer logFile.Close()
		log.SetOutput(logFile)
	}

	settings, err := loadSettings()
	if err != nil {
		log.Printf("load settings failed, using defaults: %v", err)
		settings = defaultSettings()
	}

	historyStore, err := newHistoryStore()
	if err != nil {
		log.Fatalf("failed to open history database: %v", err)
	}
	defer func() {
		if closeErr := historyStore.Close(); closeErr != nil {
			log.Printf("history close warning: %v", closeErr)
		}
	}()

	application := app.NewWithID("com.universal.video_downloader")
	window := application.NewWindow("Universal Video Downloader (Go)")

	_ = newAppUI(application, window, settings, historyStore)
	window.ShowAndRun()
}
