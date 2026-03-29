package main

import (
	"bufio"
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"os"
	"os/exec"
	"path/filepath"
	"regexp"
	"sort"
	"strconv"
	"strings"
	"sync"
)

type QualityOption struct {
	ID     string
	Label  string
	Type   string
	Height int
	Ext    string
}

type VideoInfo struct {
	Title       string
	Thumbnail   string
	Duration    int
	Uploader    string
	IsPlaylist  bool
	EntryCount  int
	Formats     []QualityOption
	Platform    string
	OriginalURL string
}

type ProgressUpdate struct {
	Status       string
	Percent      string
	PercentFloat float64
	Speed        string
	ETA          string
	Filename     string
}

type DownloadRequest struct {
	URL               string
	OutputDir         string
	FormatID          string
	AudioOnly         bool
	PreferredExt      string
	SpeedLimit        string
	DownloadSubtitles bool
	IsPlaylist        bool
	VideoInfo         *VideoInfo
}

type DownloadCallbacks struct {
	OnProgress func(ProgressUpdate)
	OnComplete func(string)
	OnError    func(string)
}

type queueItem struct {
	Title   string
	Request DownloadRequest
}

type Downloader struct {
	mu      sync.Mutex
	running bool
	cmd     *exec.Cmd
	cancel  context.CancelFunc
	history *HistoryStore
}

var (
	percentPattern  = regexp.MustCompile(`(\d+(?:\.\d+)?)%`)
	speedPattern    = regexp.MustCompile(`(?i)\sat\s+([^\s]+)`)
	etaPattern      = regexp.MustCompile(`(?i)eta\s+([0-9:]+)`)
	windowsPathExpr = regexp.MustCompile(`^[A-Za-z]:\\`)
)

func newDownloader(history *HistoryStore) *Downloader {
	return &Downloader{history: history}
}

func (d *Downloader) IsRunning() bool {
	d.mu.Lock()
	defer d.mu.Unlock()
	return d.running
}

func (d *Downloader) Cancel() {
	d.mu.Lock()
	defer d.mu.Unlock()

	if d.cancel != nil {
		d.cancel()
	}
	if d.cmd != nil && d.cmd.Process != nil {
		_ = d.cmd.Process.Kill()
	}
}

func (d *Downloader) Start(req DownloadRequest, cb DownloadCallbacks) error {
	d.mu.Lock()
	if d.running {
		d.mu.Unlock()
		return fmt.Errorf("a download is already running")
	}
	d.running = true
	d.mu.Unlock()

	if strings.TrimSpace(req.URL) == "" {
		d.finishRun(nil, nil)
		return fmt.Errorf("download URL is required")
	}
	if req.OutputDir == "" {
		req.OutputDir = defaultDownloadDir()
	}
	if req.PreferredExt == "" {
		req.PreferredExt = "mp4"
	}
	if req.FormatID == "" {
		req.FormatID = "bestvideo+bestaudio/best"
	}
	if err := os.MkdirAll(req.OutputDir, 0o755); err != nil {
		d.finishRun(nil, nil)
		return err
	}
	ytDLPBin, ok := findYTDLP()
	if !ok {
		d.finishRun(nil, nil)
		return fmt.Errorf("yt-dlp not found (place yt-dlp.exe next to the app or add it to PATH)")
	}

	ctx, cancel := context.WithCancel(context.Background())
	args := buildYTDLPArgs(req)
	cmd := exec.CommandContext(ctx, ytDLPBin, args...)

	stdout, err := cmd.StdoutPipe()
	if err != nil {
		d.finishRun(nil, nil)
		return err
	}
	stderr, err := cmd.StderrPipe()
	if err != nil {
		d.finishRun(nil, nil)
		return err
	}

	if err := cmd.Start(); err != nil {
		d.finishRun(nil, nil)
		return err
	}

	d.mu.Lock()
	d.cancel = cancel
	d.cmd = cmd
	d.mu.Unlock()

	go d.watchProcess(ctx, req, cb, stdout, stderr)
	return nil
}

func (d *Downloader) finishRun(cmd *exec.Cmd, _ context.CancelFunc) {
	d.mu.Lock()
	defer d.mu.Unlock()
	if cmd == nil || d.cmd == cmd {
		d.cmd = nil
	}
	d.cancel = nil
	d.running = false
}

func buildYTDLPArgs(req DownloadRequest) []string {
	args := []string{
		"--newline",
		"--no-warnings",
		"--continue",
		"--retries", "5",
		"--fragment-retries", "5",
		"--print", "after_move:filepath",
	}

	if ffmpegPath, ok := findFFmpeg(); ok {
		args = append(args, "--ffmpeg-location", ffmpegPath)
	}

	if strings.TrimSpace(req.SpeedLimit) != "" {
		args = append(args, "--limit-rate", strings.TrimSpace(req.SpeedLimit))
	}

	if req.DownloadSubtitles {
		args = append(args,
			"--write-sub",
			"--write-auto-sub",
			"--sub-langs", "en,ar",
		)
	}

	if req.IsPlaylist {
		args = append(args, "-o", filepath.Join(req.OutputDir, "%(playlist_title)s", "%(title)s.%(ext)s"))
	} else {
		args = append(args, "--no-playlist")
		args = append(args, "-o", filepath.Join(req.OutputDir, "%(title)s.%(ext)s"))
	}

	if req.AudioOnly {
		args = append(args,
			"-f", "bestaudio/best",
			"-x",
			"--audio-format", "mp3",
			"--audio-quality", "0",
			"--embed-thumbnail",
			"--add-metadata",
		)
	} else {
		args = append(args,
			"-f", req.FormatID,
			"--merge-output-format", req.PreferredExt,
		)
	}

	args = append(args, req.URL)
	return args
}

func (d *Downloader) watchProcess(
	ctx context.Context,
	req DownloadRequest,
	cb DownloadCallbacks,
	stdout io.ReadCloser,
	stderr io.ReadCloser,
) {
	type scannerResult struct {
		line string
		err  error
	}
	lines := make(chan scannerResult, 64)

	var wg sync.WaitGroup
	startScanner := func(r io.ReadCloser) {
		wg.Add(1)
		go func() {
			defer wg.Done()
			defer r.Close()
			scanner := bufio.NewScanner(r)
			buffer := make([]byte, 64*1024)
			scanner.Buffer(buffer, 1024*1024)
			for scanner.Scan() {
				lines <- scannerResult{line: scanner.Text()}
			}
			if err := scanner.Err(); err != nil {
				lines <- scannerResult{err: err}
			}
		}()
	}

	startScanner(stdout)
	startScanner(stderr)

	go func() {
		wg.Wait()
		close(lines)
	}()

	var finalPath string
	for res := range lines {
		if res.err != nil {
			continue
		}
		line := strings.TrimSpace(cleanANSI(res.line))
		if line == "" {
			continue
		}

		if update, ok := parseProgressLine(line); ok {
			if cb.OnProgress != nil {
				cb.OnProgress(update)
			}
			continue
		}

		if isConversionLine(line) {
			if cb.OnProgress != nil {
				cb.OnProgress(ProgressUpdate{Status: "converting", Percent: "100%", PercentFloat: 100})
			}
			continue
		}

		if looksLikePathLine(line) {
			finalPath = line
		}
	}

	d.mu.Lock()
	cmd := d.cmd
	cancel := d.cancel
	d.mu.Unlock()

	var waitErr error
	if cmd != nil {
		waitErr = cmd.Wait()
	}

	d.finishRun(cmd, cancel)

	if errors.Is(ctx.Err(), context.Canceled) {
		if cb.OnError != nil {
			cb.OnError("Download cancelled.")
		}
		return
	}

	if waitErr != nil {
		if cb.OnError != nil {
			cb.OnError(friendlyDownloadError(waitErr.Error()))
		}
		return
	}

	if req.IsPlaylist {
		if cb.OnComplete != nil {
			cb.OnComplete(req.OutputDir)
		}
		return
	}

	if finalPath == "" {
		ext := req.PreferredExt
		if req.AudioOnly {
			ext = "mp3"
		}
		title := "download"
		if req.VideoInfo != nil && strings.TrimSpace(req.VideoInfo.Title) != "" {
			title = req.VideoInfo.Title
		}
		finalPath = filepath.Join(req.OutputDir, sanitizeFilename(title)+"."+ext)
	}

	d.logHistory(req, finalPath)

	if cb.OnComplete != nil {
		cb.OnComplete(finalPath)
	}
}

func (d *Downloader) logHistory(req DownloadRequest, finalPath string) {
	if d.history == nil || req.IsPlaylist {
		return
	}

	title := "Unknown"
	thumbnail := ""
	duration := 0
	platform := ""
	if req.VideoInfo != nil {
		if req.VideoInfo.Title != "" {
			title = req.VideoInfo.Title
		}
		thumbnail = req.VideoInfo.Thumbnail
		duration = req.VideoInfo.Duration
		platform = req.VideoInfo.Platform
	}

	var size int64
	if st, err := os.Stat(finalPath); err == nil {
		size = st.Size()
	}

	_ = d.history.Add(HistoryItem{
		Title:     title,
		URL:       req.URL,
		FilePath:  finalPath,
		Size:      size,
		Duration:  duration,
		Thumbnail: thumbnail,
		Platform:  platform,
	})
}

func parseProgressLine(line string) (ProgressUpdate, bool) {
	lower := strings.ToLower(line)
	if !strings.Contains(lower, "download") || !strings.Contains(line, "%") {
		return ProgressUpdate{}, false
	}

	match := percentPattern.FindStringSubmatch(line)
	if len(match) < 2 {
		return ProgressUpdate{}, false
	}

	pctFloat, _ := strconv.ParseFloat(match[1], 64)
	update := ProgressUpdate{
		Status:       "downloading",
		Percent:      fmt.Sprintf("%.1f%%", pctFloat),
		PercentFloat: pctFloat,
	}

	if speedMatch := speedPattern.FindStringSubmatch(line); len(speedMatch) > 1 {
		update.Speed = speedMatch[1]
	}
	if etaMatch := etaPattern.FindStringSubmatch(line); len(etaMatch) > 1 {
		update.ETA = etaMatch[1]
	}

	if update.Speed == "" {
		update.Speed = "-"
	}
	if update.ETA == "" {
		update.ETA = "-"
	}

	return update, true
}

func isConversionLine(line string) bool {
	l := strings.ToLower(line)
	return strings.Contains(l, "[extractaudio]") ||
		strings.Contains(l, "[merger]") ||
		strings.Contains(l, "[ffmpeg]") ||
		strings.Contains(l, "deleting original file")
}

func looksLikePathLine(line string) bool {
	if line == "" {
		return false
	}
	if strings.Contains(line, "[") || strings.Contains(line, "]") {
		return false
	}
	if strings.Contains(line, "://") {
		return false
	}
	if windowsPathExpr.MatchString(line) || strings.HasPrefix(line, "/") {
		return true
	}
	if strings.Contains(line, string(os.PathSeparator)) && strings.Contains(line, ".") {
		return true
	}
	return false
}

func friendlyDownloadError(msg string) string {
	lower := strings.ToLower(msg)
	switch {
	case strings.Contains(lower, "cancel"):
		return "Download cancelled."
	case strings.Contains(lower, "not available"):
		return "Video is not available (possibly geo-restricted)."
	case strings.Contains(lower, "private"):
		return "This video is private."
	case strings.Contains(lower, "does not exist"), strings.Contains(lower, "removed"):
		return "Video has been removed or does not exist."
	case strings.Contains(lower, "network"), strings.Contains(lower, "connection"):
		return "Network error. Check your internet connection."
	case strings.Contains(lower, "no space"):
		return "Not enough disk space."
	default:
		if len(msg) > 240 {
			msg = msg[:240]
		}
		return "Error: " + msg
	}
}

func fetchFormats(targetURL string, extractPlaylist bool) (*VideoInfo, error) {
	if strings.TrimSpace(targetURL) == "" {
		return nil, fmt.Errorf("URL is required")
	}
	ytDLPBin, ok := findYTDLP()
	if !ok {
		return nil, fmt.Errorf("yt-dlp not found (place yt-dlp.exe next to the app or add it to PATH)")
	}

	args := []string{
		"-J",
		"--no-warnings",
		"--skip-download",
		"--socket-timeout", "15",
	}
	if extractPlaylist {
		args = append(args, "--flat-playlist", "--playlist-end", "200")
	} else {
		args = append(args, "--no-playlist")
	}
	args = append(args, targetURL)

	cmd := exec.Command(ytDLPBin, args...)
	output, err := cmd.CombinedOutput()
	if err != nil {
		trimmed := strings.TrimSpace(string(output))
		if trimmed == "" {
			return nil, err
		}
		if len(trimmed) > 260 {
			trimmed = trimmed[:260]
		}
		return nil, fmt.Errorf(trimmed)
	}

	var raw map[string]any
	if err := json.Unmarshal(output, &raw); err != nil {
		return nil, fmt.Errorf("failed to parse yt-dlp metadata: %w", err)
	}

	info := &VideoInfo{
		Title:       anyString(raw, "title", "Unknown"),
		Thumbnail:   anyString(raw, "thumbnail", ""),
		Duration:    anyInt(raw, "duration"),
		Uploader:    anyString(raw, "uploader", ""),
		IsPlaylist:  anyString(raw, "_type", "") == "playlist",
		Platform:    anyString(raw, "extractor_key", ""),
		OriginalURL: targetURL,
	}

	if entries, ok := raw["entries"].([]any); ok {
		info.EntryCount = len(entries)
	}

	if info.IsPlaylist {
		return info, nil
	}

	qualities := make([]QualityOption, 0)
	qualities = append(qualities, QualityOption{
		ID:    "bestaudio/best",
		Label: "Audio only - MP3 320kbps",
		Type:  "audio",
		Ext:   "mp3",
	})

	type candidate struct {
		id     string
		ext    string
		height int
		tbr    float64
	}
	candidates := make([]candidate, 0)
	if formats, ok := raw["formats"].([]any); ok {
		for _, item := range formats {
			m, ok := item.(map[string]any)
			if !ok {
				continue
			}
			if anyString(m, "vcodec", "none") == "none" {
				continue
			}
			h := anyInt(m, "height")
			if h <= 0 {
				continue
			}
			id := anyString(m, "format_id", "")
			if id == "" {
				continue
			}
			candidates = append(candidates, candidate{
				id:     id,
				ext:    strings.ToUpper(anyString(m, "ext", "mp4")),
				height: h,
				tbr:    anyFloat(m, "tbr"),
			})
		}
	}

	sort.Slice(candidates, func(i, j int) bool {
		return candidates[i].height > candidates[j].height
	})

	seen := map[string]bool{}
	for _, c := range candidates {
		label := fmt.Sprintf("%dp - %s", c.height, c.ext)
		if c.tbr > 0 {
			label = fmt.Sprintf("%s ~%dkbps", label, int(c.tbr))
		}
		if seen[label] {
			continue
		}
		seen[label] = true
		qualities = append(qualities, QualityOption{
			ID:     c.id,
			Label:  label,
			Type:   "video",
			Height: c.height,
			Ext:    strings.ToLower(c.ext),
		})
	}

	info.Formats = qualities
	return info, nil
}

func anyString(m map[string]any, key string, fallback string) string {
	raw, ok := m[key]
	if !ok || raw == nil {
		return fallback
	}
	if s, ok := raw.(string); ok {
		if strings.TrimSpace(s) == "" {
			return fallback
		}
		return s
	}
	return fallback
}

func anyInt(m map[string]any, key string) int {
	raw, ok := m[key]
	if !ok || raw == nil {
		return 0
	}
	switch v := raw.(type) {
	case float64:
		return int(v)
	case float32:
		return int(v)
	case int:
		return v
	case int64:
		return int(v)
	case json.Number:
		i, _ := v.Int64()
		return int(i)
	default:
		return 0
	}
}

func anyFloat(m map[string]any, key string) float64 {
	raw, ok := m[key]
	if !ok || raw == nil {
		return 0
	}
	switch v := raw.(type) {
	case float64:
		return v
	case float32:
		return float64(v)
	case int:
		return float64(v)
	case int64:
		return float64(v)
	case json.Number:
		f, _ := v.Float64()
		return f
	default:
		return 0
	}
}

func findYTDLP() (string, bool) {
	if exePath, err := os.Executable(); err == nil {
		exeDir := filepath.Dir(exePath)
		for _, name := range []string{"yt-dlp.exe", "yt-dlp"} {
			candidate := filepath.Join(exeDir, name)
			if st, statErr := os.Stat(candidate); statErr == nil && !st.IsDir() {
				return candidate, true
			}
		}
	}

	if onPath, err := exec.LookPath("yt-dlp"); err == nil {
		return onPath, true
	}
	if onPath, err := exec.LookPath("yt-dlp.exe"); err == nil {
		return onPath, true
	}
	return "", false
}

