package main

import (
	"database/sql"
	"fmt"
	"os"
	"path/filepath"
	"sync"
	"time"

	_ "modernc.org/sqlite"
)

type HistoryItem struct {
	ID        int64
	Title     string
	URL       string
	FilePath  string
	Size      int64
	Duration  int
	Thumbnail string
	Platform  string
	AddedAt   time.Time
}

type HistoryStore struct {
	mu sync.Mutex
	db *sql.DB
}

func historyDBPath() string {
	return filepath.Join(appDataDir(), "history.db")
}

func newHistoryStore() (*HistoryStore, error) {
	if err := os.MkdirAll(appDataDir(), 0o755); err != nil {
		return nil, err
	}
	db, err := sql.Open("sqlite", historyDBPath())
	if err != nil {
		return nil, err
	}
	store := &HistoryStore{db: db}
	if err := store.initSchema(); err != nil {
		_ = db.Close()
		return nil, err
	}
	return store, nil
}

func (h *HistoryStore) initSchema() error {
	h.mu.Lock()
	defer h.mu.Unlock()

	_, err := h.db.Exec(`
		CREATE TABLE IF NOT EXISTS history (
			id        INTEGER PRIMARY KEY AUTOINCREMENT,
			title     TEXT,
			url       TEXT,
			filepath  TEXT,
			size      INTEGER,
			duration  INTEGER,
			thumbnail TEXT,
			platform  TEXT,
			added_at  TEXT
		)
	`)
	return err
}

func (h *HistoryStore) Add(item HistoryItem) error {
	h.mu.Lock()
	defer h.mu.Unlock()

	addedAt := item.AddedAt
	if addedAt.IsZero() {
		addedAt = time.Now()
	}

	_, err := h.db.Exec(
		`INSERT INTO history (title, url, filepath, size, duration, thumbnail, platform, added_at)
		 VALUES (?, ?, ?, ?, ?, ?, ?, ?)`,
		item.Title,
		item.URL,
		item.FilePath,
		item.Size,
		item.Duration,
		item.Thumbnail,
		item.Platform,
		addedAt.Format(time.RFC3339),
	)
	return err
}

func (h *HistoryStore) List() ([]HistoryItem, error) {
	h.mu.Lock()
	defer h.mu.Unlock()

	rows, err := h.db.Query(`
		SELECT id, title, url, filepath, size, duration, thumbnail, platform, added_at
		FROM history
		ORDER BY added_at DESC
	`)
	if err != nil {
		return nil, err
	}
	defer rows.Close()

	items := make([]HistoryItem, 0)
	for rows.Next() {
		var item HistoryItem
		var title sql.NullString
		var url sql.NullString
		var filePath sql.NullString
		var size sql.NullInt64
		var duration sql.NullInt64
		var thumbnail sql.NullString
		var platform sql.NullString
		var addedAtText sql.NullString
		if scanErr := rows.Scan(
			&item.ID,
			&title,
			&url,
			&filePath,
			&size,
			&duration,
			&thumbnail,
			&platform,
			&addedAtText,
		); scanErr != nil {
			return nil, scanErr
		}

		if title.Valid {
			item.Title = title.String
		}
		if url.Valid {
			item.URL = url.String
		}
		if filePath.Valid {
			item.FilePath = filePath.String
		}
		if size.Valid {
			item.Size = size.Int64
		}
		if duration.Valid {
			item.Duration = int(duration.Int64)
		}
		if thumbnail.Valid {
			item.Thumbnail = thumbnail.String
		}
		if platform.Valid {
			item.Platform = platform.String
		}

		if addedAtText.Valid {
			if ts, parseErr := time.Parse(time.RFC3339, addedAtText.String); parseErr == nil {
				item.AddedAt = ts
			}
		}
		items = append(items, item)
	}
	if err := rows.Err(); err != nil {
		return nil, err
	}
	return items, nil
}

func (h *HistoryStore) Delete(id int64) error {
	h.mu.Lock()
	defer h.mu.Unlock()

	_, err := h.db.Exec(`DELETE FROM history WHERE id = ?`, id)
	return err
}

func (h *HistoryStore) Clear() error {
	h.mu.Lock()
	defer h.mu.Unlock()

	_, err := h.db.Exec(`DELETE FROM history`)
	return err
}

func (h *HistoryStore) Close() error {
	h.mu.Lock()
	defer h.mu.Unlock()
	if h.db == nil {
		return nil
	}
	if err := h.db.Close(); err != nil {
		return fmt.Errorf("close history db: %w", err)
	}
	h.db = nil
	return nil
}
