package main

import (
	"bytes"
	"fmt"
	"io"
	"net/http"
	"os"
	"path/filepath"
	"strings"
	"sync"
	"time"

	"fyne.io/fyne/v2"
	"fyne.io/fyne/v2/canvas"
	"fyne.io/fyne/v2/container"
	"fyne.io/fyne/v2/dialog"
	"fyne.io/fyne/v2/layout"
	"fyne.io/fyne/v2/theme"
	"fyne.io/fyne/v2/widget"
)

type AppUI struct {
	app    fyne.App
	window fyne.Window

	historyStore *HistoryStore
	downloader   *Downloader
	settings     Settings

	mu sync.Mutex

	videoInfo       *VideoInfo
	qualityByLabel  map[string]QualityOption
	queue           []queueItem
	queueSelected   int
	queueRunning    bool
	historyItems    []HistoryItem
	historySelected int

	urlEntry          *widget.Entry
	dirEntry          *widget.Entry
	fetchModeSelect   *widget.Select
	fetchButton       *widget.Button
	qualitySelect     *widget.Select
	downloadType      *widget.Select
	playlistCheck     *widget.Check
	subtitlesCheck    *widget.Check
	statusLabel       *widget.Label
	progressBar       *widget.ProgressBar
	percentLabel      *widget.Label
	speedLabel        *widget.Label
	etaLabel          *widget.Label
	downloadButton    *widget.Button
	cancelButton      *widget.Button
	addQueueButton    *widget.Button
	thumbImage        *canvas.Image
	thumbTitle        *widget.Label
	thumbMeta         *widget.Label
	queueList         *widget.List
	queueInfoLabel    *widget.Label
	historyList       *widget.List
	historyInfoLabel  *widget.Label
	settingsDirEntry  *widget.Entry
	settingsQuality   *widget.Entry
	settingsExt       *widget.Select
	settingsSpeed     *widget.Entry
	settingsSubs      *widget.Check
	settingsAutoPaste *widget.Check
	settingsTheme     *widget.Select
	ffmpegStatus      *widget.Label
}

func newAppUI(a fyne.App, w fyne.Window, settings Settings, history *HistoryStore) *AppUI {
	ui := &AppUI{
		app:            a,
		window:         w,
		historyStore:   history,
		downloader:     newDownloader(history),
		settings:       settings,
		qualityByLabel: map[string]QualityOption{},
		queueSelected:  -1,
		historySelected: -1,
	}

	ui.applyTheme(settings.Theme)

	tabs := container.NewAppTabs(
		container.NewTabItem("Download", ui.buildDownloadTab()),
		container.NewTabItem("Queue", ui.buildQueueTab()),
		container.NewTabItem("History", ui.buildHistoryTab()),
		container.NewTabItem("Settings", ui.buildSettingsTab()),
	)
	tabs.SetTabLocation(container.TabLocationTop)

	w.SetContent(tabs)
	w.Resize(fyne.NewSize(980, 760))
	w.SetMaster()

	ui.refreshHistory()
	ui.updateFFmpegStatus()
	ui.resetProgressUI()
	ui.setStatus("Ready. Paste a URL and fetch info.", false)

	return ui
}

func (u *AppUI) buildDownloadTab() fyne.CanvasObject {
	u.urlEntry = widget.NewEntry()
	u.urlEntry.SetPlaceHolder("https://www.youtube.com/watch?v=...")

	u.dirEntry = widget.NewEntry()
	u.dirEntry.SetText(u.settings.DownloadDir)

	u.fetchModeSelect = widget.NewSelect([]string{"Single Video", "Full Playlist"}, nil)
	u.fetchModeSelect.SetSelected("Single Video")

	pasteBtn := widget.NewButton("Paste", func() {
		clip := strings.TrimSpace(u.window.Clipboard().Content())
		if clip != "" {
			u.urlEntry.SetText(clip)
		}
	})

	u.fetchButton = widget.NewButton("Fetch Info", u.fetchInfo)

	browseDownloadBtn := widget.NewButton("Browse", func() {
		dialog.NewFolderOpen(func(uri fyne.ListableURI, err error) {
			if err != nil {
				u.setStatus("Failed to open folder picker: "+err.Error(), true)
				return
			}
			if uri != nil {
				u.dirEntry.SetText(uri.Path())
			}
		}, u.window).Show()
	})

	urlRow := container.NewBorder(nil, nil, nil, container.NewHBox(pasteBtn, u.fetchButton), u.urlEntry)
	dirRow := container.NewBorder(nil, nil, nil, browseDownloadBtn, u.dirEntry)

	urlCard := widget.NewCard("Video / Playlist URL", "", container.NewVBox(
		urlRow,
		container.NewGridWithColumns(2,
			container.NewHBox(widget.NewLabel("Fetch mode:"), u.fetchModeSelect),
			container.NewHBox(widget.NewLabel("Playlist URL hint:"), widget.NewLabel("YouTube links with list=...")),
		),
		widget.NewLabel("Save to:"),
		dirRow,
	))

	u.thumbImage = canvas.NewImageFromResource(theme.FyneLogo())
	u.thumbImage.FillMode = canvas.ImageFillContain
	u.thumbImage.SetMinSize(fyne.NewSize(360, 200))

	u.thumbTitle = widget.NewLabel("No video loaded")
	u.thumbTitle.Wrapping = fyne.TextWrapWord
	u.thumbTitle.TextStyle = fyne.TextStyle{Bold: true}

	u.thumbMeta = widget.NewLabel("Fetch a URL to view thumbnail and metadata")
	u.thumbMeta.Wrapping = fyne.TextWrapWord

	thumbCard := widget.NewCard("Thumbnail Preview", "", container.NewVBox(
		u.thumbImage,
		u.thumbTitle,
		u.thumbMeta,
	))

	u.qualitySelect = widget.NewSelect([]string{"Fetch a URL first"}, nil)
	u.qualitySelect.Disable()

	u.downloadType = widget.NewSelect([]string{"Video", "Audio Only (MP3)"}, func(selected string) {
		if selected == "Audio Only (MP3)" {
			u.qualitySelect.Disable()
			return
		}
		if u.videoInfo != nil && !u.videoInfo.IsPlaylist {
			u.qualitySelect.Enable()
		}
	})
	u.downloadType.SetSelected("Video")

	u.playlistCheck = widget.NewCheck("Playlist Mode", nil)
	u.playlistCheck.SetChecked(false)

	u.subtitlesCheck = widget.NewCheck("Download subtitles (EN & AR)", nil)
	u.subtitlesCheck.SetChecked(u.settings.DownloadSubtitles)

	u.downloadButton = widget.NewButton("Download Now", u.startDownload)
	u.downloadButton.Importance = widget.HighImportance

	u.addQueueButton = widget.NewButton("Add to Queue", u.addToQueue)

	u.cancelButton = widget.NewButton("Cancel", func() {
		u.downloader.Cancel()
		u.setStatus("Cancelling download...", false)
	})
	u.cancelButton.Disable()

	u.progressBar = widget.NewProgressBar()
	u.percentLabel = widget.NewLabel("0%")
	u.speedLabel = widget.NewLabel("-")
	u.etaLabel = widget.NewLabel("-")
	u.statusLabel = widget.NewLabel("")
	u.statusLabel.Wrapping = fyne.TextWrapWord

	optionsCard := widget.NewCard("Download Options", "", container.NewVBox(
		widget.NewLabel("Quality / Format"),
		u.qualitySelect,
		widget.NewLabel("Download Type"),
		u.downloadType,
		u.playlistCheck,
		u.subtitlesCheck,
		container.NewHBox(u.addQueueButton, layout.NewSpacer(), u.cancelButton, u.downloadButton),
		widget.NewSeparator(),
		u.progressBar,
		container.NewGridWithColumns(3,
			container.NewHBox(widget.NewLabel("Progress:"), u.percentLabel),
			container.NewHBox(widget.NewLabel("Speed:"), u.speedLabel),
			container.NewHBox(widget.NewLabel("ETA:"), u.etaLabel),
		),
		u.statusLabel,
	))

	left := container.NewVBox(urlCard, thumbCard)
	right := container.NewVBox(optionsCard)

	return container.NewHSplit(left, right)
}

func (u *AppUI) buildQueueTab() fyne.CanvasObject {
	u.queueInfoLabel = widget.NewLabel("Queue is empty")
	u.queueInfoLabel.Wrapping = fyne.TextWrapWord

	u.queueList = widget.NewList(
		func() int {
			u.mu.Lock()
			defer u.mu.Unlock()
			return len(u.queue)
		},
		func() fyne.CanvasObject {
			return widget.NewLabel("template")
		},
		func(id widget.ListItemID, obj fyne.CanvasObject) {
			label := obj.(*widget.Label)
			u.mu.Lock()
			defer u.mu.Unlock()
			if id >= len(u.queue) {
				label.SetText("")
				return
			}
			item := u.queue[id]
			prefix := "[Video]"
			if item.Request.AudioOnly {
				prefix = "[Audio]"
			}
			label.SetText(fmt.Sprintf("%s %s", prefix, truncate(item.Title, 80)))
		},
	)
	u.queueList.OnSelected = func(id widget.ListItemID) {
		u.queueSelected = int(id)
	}
	u.queueList.OnUnselected = func(id widget.ListItemID) {
		if u.queueSelected == int(id) {
			u.queueSelected = -1
		}
	}

	startBtn := widget.NewButton("Start Queue", func() {
		u.startQueue()
	})
	removeBtn := widget.NewButton("Remove Selected", func() {
		u.removeQueueSelection()
	})
	clearBtn := widget.NewButton("Clear Queue", func() {
		u.mu.Lock()
		u.queue = nil
		u.queueSelected = -1
		u.mu.Unlock()
		u.refreshQueueList()
		u.setStatus("Queue cleared.", false)
	})

	return container.NewBorder(
		container.NewVBox(
			widget.NewLabelWithStyle("Download Queue", fyne.TextAlignLeading, fyne.TextStyle{Bold: true}),
			u.queueInfoLabel,
		),
		container.NewHBox(startBtn, removeBtn, clearBtn),
		nil,
		nil,
		u.queueList,
	)
}

func (u *AppUI) buildHistoryTab() fyne.CanvasObject {
	u.historyInfoLabel = widget.NewLabel("No downloads yet")
	u.historyInfoLabel.Wrapping = fyne.TextWrapWord

	u.historyList = widget.NewList(
		func() int {
			u.mu.Lock()
			defer u.mu.Unlock()
			return len(u.historyItems)
		},
		func() fyne.CanvasObject {
			l := widget.NewLabel("template")
			l.Wrapping = fyne.TextWrapWord
			return l
		},
		func(id widget.ListItemID, obj fyne.CanvasObject) {
			label := obj.(*widget.Label)
			u.mu.Lock()
			defer u.mu.Unlock()
			if id >= len(u.historyItems) {
				label.SetText("")
				return
			}
			item := u.historyItems[id]
			date := item.AddedAt.Format("2006-01-02 15:04")
			if item.AddedAt.IsZero() {
				date = "-"
			}
			label.SetText(fmt.Sprintf("%s\n%s | %s | %s", truncate(item.Title, 90), date, formatSize(item.Size), formatDuration(item.Duration)))
		},
	)
	u.historyList.OnSelected = func(id widget.ListItemID) {
		u.historySelected = int(id)
	}
	u.historyList.OnUnselected = func(id widget.ListItemID) {
		if u.historySelected == int(id) {
			u.historySelected = -1
		}
	}

	refreshBtn := widget.NewButton("Refresh", u.refreshHistory)
	openBtn := widget.NewButton("Open Folder", u.openHistorySelection)
	deleteBtn := widget.NewButton("Delete Selected", u.deleteHistorySelection)
	clearBtn := widget.NewButton("Clear All", func() {
		dialog.NewConfirm("Clear History", "Clear all download history?", func(ok bool) {
			if !ok {
				return
			}
			if err := u.historyStore.Clear(); err != nil {
				u.setStatus("Failed to clear history: "+err.Error(), true)
				return
			}
			u.refreshHistory()
			u.setStatus("History cleared.", false)
		}, u.window).Show()
	})

	return container.NewBorder(
		container.NewVBox(
			widget.NewLabelWithStyle("Download History", fyne.TextAlignLeading, fyne.TextStyle{Bold: true}),
			u.historyInfoLabel,
		),
		container.NewHBox(refreshBtn, openBtn, deleteBtn, clearBtn),
		nil,
		nil,
		u.historyList,
	)
}

func (u *AppUI) buildSettingsTab() fyne.CanvasObject {
	u.settingsDirEntry = widget.NewEntry()
	u.settingsDirEntry.SetText(u.settings.DownloadDir)

	u.settingsQuality = widget.NewEntry()
	u.settingsQuality.SetText(u.settings.DefaultQuality)

	u.settingsExt = widget.NewSelect([]string{"mp4", "mkv", "webm"}, nil)
	u.settingsExt.SetSelected(u.settings.PreferredExt)

	u.settingsSpeed = widget.NewEntry()
	u.settingsSpeed.SetText(u.settings.SpeedLimit)
	u.settingsSpeed.SetPlaceHolder("e.g. 2M or 500K")

	u.settingsSubs = widget.NewCheck("Default: Download subtitles (EN & AR)", nil)
	u.settingsSubs.SetChecked(u.settings.DownloadSubtitles)

	u.settingsAutoPaste = widget.NewCheck("Auto-paste URL from clipboard when URL is empty", nil)
	u.settingsAutoPaste.SetChecked(u.settings.AutoPaste)

	u.settingsTheme = widget.NewSelect([]string{"dark", "light", "system"}, nil)
	u.settingsTheme.SetSelected(u.settings.Theme)

	u.ffmpegStatus = widget.NewLabel("")
	u.ffmpegStatus.Wrapping = fyne.TextWrapWord

	browseBtn := widget.NewButton("Browse", func() {
		dialog.NewFolderOpen(func(uri fyne.ListableURI, err error) {
			if err != nil {
				u.setStatus("Failed to open folder picker: "+err.Error(), true)
				return
			}
			if uri != nil {
				u.settingsDirEntry.SetText(uri.Path())
			}
		}, u.window).Show()
	})

	autoFFmpegBtn := widget.NewButton("Auto-Download ffmpeg (Windows)", func() {
		u.ffmpegStatus.SetText("Downloading ffmpeg...")
		downloadFFmpegWindows(
			func(msg string) {
				runOnMain(func() {
					u.ffmpegStatus.SetText(msg)
				})
			},
			func(path string) {
				runOnMain(func() {
					u.ffmpegStatus.SetText("Installed: " + path)
					u.setStatus("ffmpeg downloaded successfully.", false)
				})
			},
			func(err error) {
				runOnMain(func() {
					u.ffmpegStatus.SetText("Error: " + err.Error())
					u.setStatus("ffmpeg download failed: "+err.Error(), true)
				})
			},
		)
	})

	saveBtn := widget.NewButton("Save Settings", func() {
		updated := Settings{
			DownloadDir:       strings.TrimSpace(u.settingsDirEntry.Text),
			DefaultQuality:    strings.TrimSpace(u.settingsQuality.Text),
			PreferredExt:      u.settingsExt.Selected,
			SpeedLimit:        strings.TrimSpace(u.settingsSpeed.Text),
			DownloadSubtitles: u.settingsSubs.Checked,
			Theme:             u.settingsTheme.Selected,
			AutoPaste:         u.settingsAutoPaste.Checked,
		}
		if updated.DownloadDir == "" {
			u.setStatus("Download directory is required.", true)
			return
		}
		if err := os.MkdirAll(updated.DownloadDir, 0o755); err != nil {
			u.setStatus("Cannot use download directory: "+err.Error(), true)
			return
		}
		if err := saveSettings(updated); err != nil {
			u.setStatus("Failed to save settings: "+err.Error(), true)
			return
		}
		u.settings = updated
		u.applyTheme(updated.Theme)
		u.dirEntry.SetText(updated.DownloadDir)
		u.subtitlesCheck.SetChecked(updated.DownloadSubtitles)
		u.updateFFmpegStatus()
		u.setStatus("Settings saved.", false)
	})
	saveBtn.Importance = widget.HighImportance

	form := container.NewVBox(
		widget.NewLabelWithStyle("Application Settings", fyne.TextAlignLeading, fyne.TextStyle{Bold: true}),
		widget.NewLabel("Download Directory"),
		container.NewBorder(nil, nil, nil, browseBtn, u.settingsDirEntry),
		widget.NewLabel("Default Quality Expression (yt-dlp format)"),
		u.settingsQuality,
		widget.NewLabel("Preferred Video Extension"),
		u.settingsExt,
		widget.NewLabel("Speed Limit"),
		u.settingsSpeed,
		u.settingsSubs,
		u.settingsAutoPaste,
		widget.NewLabel("Theme"),
		u.settingsTheme,
		widget.NewSeparator(),
		widget.NewLabelWithStyle("ffmpeg", fyne.TextAlignLeading, fyne.TextStyle{Bold: true}),
		u.ffmpegStatus,
		autoFFmpegBtn,
		layout.NewSpacer(),
		saveBtn,
	)

	return container.NewVScroll(form)
}

func (u *AppUI) applyTheme(mode string) {
	switch mode {
	case "light":
		u.app.Settings().SetTheme(theme.LightTheme())
	case "system":
		u.app.Settings().SetTheme(theme.DefaultTheme())
	default:
		u.app.Settings().SetTheme(theme.DarkTheme())
	}
}

func (u *AppUI) updateFFmpegStatus() {
	version := ffmpegVersion()
	if u.ffmpegStatus != nil {
		u.ffmpegStatus.SetText(version)
	}
}

func (u *AppUI) setStatus(msg string, isError bool) {
	if isError {
		u.statusLabel.TextStyle = fyne.TextStyle{Bold: true}
	} else {
		u.statusLabel.TextStyle = fyne.TextStyle{}
	}
	u.statusLabel.SetText(msg)
}

func (u *AppUI) resetProgressUI() {
	u.progressBar.SetValue(0)
	u.percentLabel.SetText("0%")
	u.speedLabel.SetText("-")
	u.etaLabel.SetText("-")
}

func (u *AppUI) fetchInfo() {
	url := strings.TrimSpace(u.urlEntry.Text)
	if url == "" && u.settings.AutoPaste {
		clip := strings.TrimSpace(u.window.Clipboard().Content())
		if strings.HasPrefix(strings.ToLower(clip), "http") {
			url = clip
			u.urlEntry.SetText(clip)
		}
	}
	if !isValidURL(url) {
		u.setStatus("Please enter a valid URL.", true)
		return
	}

	u.fetchButton.Disable()
	u.setStatus("Fetching metadata...", false)
	u.thumbTitle.SetText("Fetching...")
	u.thumbMeta.SetText("")
	u.resetProgressUI()

	extractPlaylist := u.fetchModeSelect.Selected == "Full Playlist"
	go func() {
		info, err := fetchFormats(url, extractPlaylist)
		runOnMain(func() {
			u.fetchButton.Enable()
			if err != nil {
				u.setStatus("Fetch failed: "+err.Error(), true)
				return
			}
			u.applyFetchedInfo(info)
		})
	}()
}

func (u *AppUI) applyFetchedInfo(info *VideoInfo) {
	u.videoInfo = info
	u.qualityByLabel = map[string]QualityOption{}

	u.thumbTitle.SetText(info.Title)
	metaParts := make([]string, 0, 3)
	if info.Uploader != "" {
		metaParts = append(metaParts, "Uploader: "+info.Uploader)
	}
	if info.Duration > 0 {
		metaParts = append(metaParts, "Duration: "+formatDuration(info.Duration))
	}
	if info.IsPlaylist {
		metaParts = append(metaParts, fmt.Sprintf("Playlist entries: %d", info.EntryCount))
	}
	u.thumbMeta.SetText(strings.Join(metaParts, " | "))

	if info.IsPlaylist {
		u.qualitySelect.Options = []string{"Playlist (best quality)"}
		u.qualitySelect.SetSelected("Playlist (best quality)")
		u.qualitySelect.Disable()
		u.playlistCheck.SetChecked(true)
		u.setStatus(fmt.Sprintf("Playlist detected with %d entries.", info.EntryCount), false)
	} else {
		options := make([]string, 0, len(info.Formats))
		for _, f := range info.Formats {
			options = append(options, f.Label)
			u.qualityByLabel[f.Label] = f
		}
		if len(options) == 0 {
			options = []string{"Best Available"}
		}
		u.qualitySelect.Options = options
		u.qualitySelect.SetSelected(options[0])
		if u.downloadType.Selected == "Video" {
			u.qualitySelect.Enable()
		}
		u.setStatus(fmt.Sprintf("Found %d quality options.", len(options)), false)
	}
	u.qualitySelect.Refresh()

	if info.Thumbnail != "" {
		go u.loadThumbnail(info.Thumbnail)
	}
}

func (u *AppUI) loadThumbnail(thumbnailURL string) {
	client := &http.Client{Timeout: 12 * time.Second}
	resp, err := client.Get(thumbnailURL)
	if err != nil {
		return
	}
	defer resp.Body.Close()
	if resp.StatusCode < 200 || resp.StatusCode > 299 {
		return
	}
	data, err := ioReadAllLimit(resp.Body, 8*1024*1024)
	if err != nil {
		return
	}
	res := fyne.NewStaticResource("thumbnail", data)

	runOnMain(func() {
		u.thumbImage.Resource = res
		u.thumbImage.Refresh()
	})
}

func (u *AppUI) selectedFormatID() string {
	if u.downloadType.Selected == "Audio Only (MP3)" {
		return "bestaudio/best"
	}
	label := strings.TrimSpace(u.qualitySelect.Selected)
	if label == "" {
		return u.settings.DefaultQuality
	}
	if option, ok := u.qualityByLabel[label]; ok {
		if option.Type == "audio" {
			return "bestaudio/best"
		}
		if option.ID != "" {
			return option.ID + "+bestaudio/best"
		}
	}
	return u.settings.DefaultQuality
}

func (u *AppUI) buildCurrentRequest() (DownloadRequest, string, error) {
	url := strings.TrimSpace(u.urlEntry.Text)
	if !isValidURL(url) {
		return DownloadRequest{}, "", fmt.Errorf("invalid URL")
	}
	outputDir := strings.TrimSpace(u.dirEntry.Text)
	if outputDir == "" {
		outputDir = u.settings.DownloadDir
	}
	if outputDir == "" {
		outputDir = defaultDownloadDir()
	}
	if err := os.MkdirAll(outputDir, 0o755); err != nil {
		return DownloadRequest{}, "", err
	}

	isPlaylist := u.playlistCheck.Checked || isPlaylistURL(url)
	audioOnly := u.downloadType.Selected == "Audio Only (MP3)"
	request := DownloadRequest{
		URL:               url,
		OutputDir:         outputDir,
		FormatID:          u.selectedFormatID(),
		AudioOnly:         audioOnly,
		PreferredExt:      u.settings.PreferredExt,
		SpeedLimit:        strings.TrimSpace(u.settings.SpeedLimit),
		DownloadSubtitles: u.subtitlesCheck.Checked,
		IsPlaylist:        isPlaylist,
	}

	title := url
	if u.videoInfo != nil {
		copy := *u.videoInfo
		request.VideoInfo = &copy
		if strings.TrimSpace(copy.Title) != "" {
			title = copy.Title
		}
		if copy.IsPlaylist {
			request.IsPlaylist = true
		}
	}

	if request.PreferredExt == "" {
		request.PreferredExt = "mp4"
	}
	if request.FormatID == "" {
		request.FormatID = "bestvideo+bestaudio/best"
	}

	return request, title, nil
}

func (u *AppUI) startDownload() {
	if u.downloader.IsRunning() {
		u.setStatus("A download is already in progress.", true)
		return
	}
	request, _, err := u.buildCurrentRequest()
	if err != nil {
		u.setStatus(err.Error(), true)
		return
	}

	u.resetProgressUI()
	u.downloadButton.Disable()
	u.cancelButton.Enable()
	u.setStatus("Starting download...", false)

	u.startRequest(request)
}

func (u *AppUI) startRequest(request DownloadRequest) {
	err := u.downloader.Start(request, DownloadCallbacks{
		OnProgress: func(update ProgressUpdate) {
			runOnMain(func() {
				u.handleProgress(update)
			})
		},
		OnComplete: func(path string) {
			runOnMain(func() {
				u.handleCompletion(path)
			})
		},
		OnError: func(msg string) {
			runOnMain(func() {
				u.handleError(msg)
			})
		},
	})
	if err != nil {
		u.downloadButton.Enable()
		u.cancelButton.Disable()
		u.setStatus("Failed to start download: "+err.Error(), true)
		if u.queueRunning {
			u.processQueue()
		}
	}
}

func (u *AppUI) handleProgress(update ProgressUpdate) {
	if update.PercentFloat >= 0 {
		u.progressBar.SetValue(update.PercentFloat / 100)
		u.percentLabel.SetText(update.Percent)
	}
	if update.Speed != "" {
		u.speedLabel.SetText(update.Speed)
	}
	if update.ETA != "" {
		u.etaLabel.SetText(update.ETA)
	}

	switch update.Status {
	case "converting":
		u.setStatus("Converting / merging...", false)
	default:
		u.setStatus("Downloading...", false)
	}
}

func (u *AppUI) handleCompletion(path string) {
	u.progressBar.SetValue(1)
	u.percentLabel.SetText("100%")
	u.speedLabel.SetText("-")
	u.etaLabel.SetText("-")
	u.downloadButton.Enable()
	u.cancelButton.Disable()

	display := path
	if requestLooksDirectory(path) {
		display = path
	} else {
		display = filepath.Base(path)
	}
	u.setStatus("Done. Saved: "+display, false)
	u.refreshHistory()

	if u.queueRunning {
		u.processQueue()
	}
}

func requestLooksDirectory(path string) bool {
	if path == "" {
		return false
	}
	st, err := os.Stat(path)
	if err != nil {
		return false
	}
	return st.IsDir()
}

func (u *AppUI) handleError(msg string) {
	u.downloadButton.Enable()
	u.cancelButton.Disable()
	u.setStatus(msg, true)
	if u.queueRunning {
		u.processQueue()
	}
}

func (u *AppUI) addToQueue() {
	request, title, err := u.buildCurrentRequest()
	if err != nil {
		u.setStatus(err.Error(), true)
		return
	}

	u.mu.Lock()
	u.queue = append(u.queue, queueItem{Title: title, Request: request})
	u.mu.Unlock()

	u.refreshQueueList()
	u.setStatus("Added to queue: "+truncate(title, 60), false)
}

func (u *AppUI) refreshQueueList() {
	u.mu.Lock()
	count := len(u.queue)
	u.mu.Unlock()

	if count == 0 {
		u.queueInfoLabel.SetText("Queue is empty")
	} else {
		u.queueInfoLabel.SetText(fmt.Sprintf("%d item(s) in queue", count))
	}
	u.queueList.Refresh()
}

func (u *AppUI) removeQueueSelection() {
	u.mu.Lock()
	idx := u.queueSelected
	if idx >= 0 && idx < len(u.queue) {
		u.queue = append(u.queue[:idx], u.queue[idx+1:]...)
	}
	u.queueSelected = -1
	u.mu.Unlock()

	u.refreshQueueList()
}

func (u *AppUI) startQueue() {
	if u.downloader.IsRunning() {
		u.setStatus("A download is already running.", true)
		return
	}
	u.mu.Lock()
	if len(u.queue) == 0 {
		u.mu.Unlock()
		u.setStatus("Queue is empty.", true)
		return
	}
	u.queueRunning = true
	u.mu.Unlock()

	u.processQueue()
}

func (u *AppUI) processQueue() {
	if u.downloader.IsRunning() {
		return
	}

	u.mu.Lock()
	if len(u.queue) == 0 {
		u.queueRunning = false
		u.mu.Unlock()
		u.refreshQueueList()
		u.setStatus("Queue finished.", false)
		return
	}
	item := u.queue[0]
	u.queue = u.queue[1:]
	u.mu.Unlock()

	u.refreshQueueList()
	u.resetProgressUI()
	u.downloadButton.Disable()
	u.cancelButton.Enable()
	u.setStatus("Queue: downloading "+truncate(item.Title, 60), false)
	u.startRequest(item.Request)
}

func (u *AppUI) refreshHistory() {
	items, err := u.historyStore.List()
	if err != nil {
		u.setStatus("Failed to load history: "+err.Error(), true)
		return
	}
	u.mu.Lock()
	u.historyItems = items
	u.historySelected = -1
	u.mu.Unlock()

	if len(items) == 0 {
		u.historyInfoLabel.SetText("No downloads yet")
	} else {
		u.historyInfoLabel.SetText(fmt.Sprintf("%d items", len(items)))
	}
	u.historyList.Refresh()
}

func (u *AppUI) openHistorySelection() {
	u.mu.Lock()
	idx := u.historySelected
	if idx < 0 || idx >= len(u.historyItems) {
		u.mu.Unlock()
		u.setStatus("Select a history item first.", true)
		return
	}
	path := u.historyItems[idx].FilePath
	u.mu.Unlock()

	if err := openFolder(path); err != nil {
		u.setStatus("Could not open folder: "+err.Error(), true)
		return
	}
}

func (u *AppUI) deleteHistorySelection() {
	u.mu.Lock()
	idx := u.historySelected
	if idx < 0 || idx >= len(u.historyItems) {
		u.mu.Unlock()
		u.setStatus("Select a history item first.", true)
		return
	}
	id := u.historyItems[idx].ID
	u.mu.Unlock()

	if err := u.historyStore.Delete(id); err != nil {
		u.setStatus("Delete failed: "+err.Error(), true)
		return
	}
	u.refreshHistory()
	u.setStatus("History item deleted.", false)
}

func runOnMain(fn func()) {
	fn()
}

func ioReadAllLimit(reader io.Reader, limit int64) ([]byte, error) {
	var buf bytes.Buffer
	if limit > 0 {
		_, err := io.CopyN(&buf, reader, limit)
		if err != nil && err != io.EOF {
			return nil, err
		}
		if err == nil {
			return buf.Bytes(), nil
		}
		return buf.Bytes(), nil
	}
	_, err := io.Copy(&buf, reader)
	if err != nil {
		return nil, err
	}
	return buf.Bytes(), nil
}
