package main

import (
	"context"
	"encoding/json"
	"log"
	"os"
	"strconv"
	"strings"
	"time"
)

// trailerEntry is one row of /workspace/media/trailer-manifest.json (a JSON
// array). Unknown manifest fields are ignored by default Go decoding.
type trailerEntry struct {
	TmdbID  int    `json:"tmdb_id"`
	TitleID int64  `json:"title_id,omitempty"`
	Title   string `json:"title"`
	Year    int    `json:"year"`
	Outcome string `json:"outcome"`
	Reason  string `json:"reason,omitempty"`
}

// Card and CardRow use the exact wire shape of the HolyArrs home-widget
// strict decoder, which refuses unknown fields.
type Card struct {
	Title string    `json:"title"`
	Rows  []CardRow `json:"rows"`
}

type CardRow struct {
	Text    string `json:"text"`
	Sub     string `json:"sub,omitempty"`
	TitleID int64  `json:"title_id,omitempty"`
}

const maxCardRows = 20

// buildCard renders the Fresh Trailers card from the manifest: queued
// trailers only (title not yet in the library), newest shelf state.
func buildCard(entries []trailerEntry) Card {
	rows := make([]CardRow, 0, len(entries))
	for _, e := range entries {
		if e.Outcome != "queued" {
			continue
		}
		if len(rows) >= maxCardRows {
			break
		}
		text := e.Title
		if e.Year > 0 {
			text = e.Title + " (" + strconv.Itoa(e.Year) + ")"
		}
		sub := "Trailer ready to screen"
		if e.Reason != "" {
			sub = e.Reason
		}
		row := CardRow{Text: stripAngle(stripToRunes(text, 200)), Sub: stripAngle(stripToRunes(sub, 200))}
		if e.TitleID > 0 {
			row.TitleID = e.TitleID
		}
		rows = append(rows, row)
	}
	return Card{Title: "Fresh Trailers", Rows: rows}
}

// stripAngle removes < and > (the card decoder refuses them).
func stripAngle(s string) string {
	return strings.NewReplacer("<", "", ">", "").Replace(s)
}

// stripToRunes truncates s to at most n runes.
func stripToRunes(s string, n int) string {
	r := []rune(s)
	if len(r) > n {
		return string(r[:n])
	}
	return s
}

// readManifest returns the queued-relevant entries and the file's mtime. A
// missing or unreadable manifest yields no entries (empty card).
func readManifest(path string) ([]trailerEntry, time.Time) {
	fi, err := os.Stat(path)
	if err != nil {
		return nil, time.Time{}
	}
	data, err := os.ReadFile(path)
	if err != nil {
		return nil, fi.ModTime()
	}
	var entries []trailerEntry
	if err := json.Unmarshal(data, &entries); err != nil {
		log.Printf("widget: unparsing trailer manifest %s: %v (showing empty card)", path, err)
		return nil, fi.ModTime()
	}
	return entries, fi.ModTime()
}

// runWidgetLoop declares the card immediately, then re-declares whenever the
// manifest file's mtime changes (checked every 60s). Declare errors are
// logged; the loop keeps running. ctx cancellation stops it.
func runWidgetLoop(ctx context.Context, hc *holyarrsClient, workspace string) {
	if workspace == "" {
		log.Println("widget: workspace folder not approved; widget disabled")
		return
	}
	manifestPath := workspace + "/media/trailer-manifest.json"
	declare := func() {
		entries, _ := readManifest(manifestPath)
		if err := hc.declareWidget(ctx, buildCard(entries)); err != nil {
			log.Printf("widget: declare failed: %v", err)
		}
	}
	declare()
	_, lastMod := readManifest(manifestPath)
	ticker := time.NewTicker(60 * time.Second)
	defer ticker.Stop()
	for {
		select {
		case <-ctx.Done():
			return
		case <-ticker.C:
			fi, err := os.Stat(manifestPath)
			if err != nil {
				continue
			}
			if !fi.ModTime().Equal(lastMod) {
				lastMod = fi.ModTime()
				declare()
			}
		}
	}
}
