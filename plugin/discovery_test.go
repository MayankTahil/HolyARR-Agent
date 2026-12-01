package main

import (
	"encoding/json"
	"testing"
	"time"
)

// Pins the confirmed wire shape of one HolyArrs stdin event line.
func TestEventLineUnmarshal(t *testing.T) {
	line := `{"event":"library.add","id":4182,"delivery":"c562d0875d914e3b","at":"2026-11-24T06:15:47Z","payload":{"moment":"add","event_kind":"title_added","subject":"Added: Arrival (2016)","text":"Added Arrival","movie":{"id":1,"name":"Arrival","year":2016,"tmdb":"329865","imdb":"tt2543164"},"data":{}}}`
	var ev EventLine
	if err := json.Unmarshal([]byte(line), &ev); err != nil {
		t.Fatalf("unmarshal event line: %v", err)
	}
	if ev.Event != "library.add" {
		t.Errorf("event = %q, want library.add", ev.Event)
	}
	if ev.ID != 4182 {
		t.Errorf("id = %d, want 4182", ev.ID)
	}
	if ev.Delivery != "c562d0875d914e3b" {
		t.Errorf("delivery = %q, want c562d0875d914e3b", ev.Delivery)
	}
	wantAt := time.Date(2026, time.November, 24, 6, 15, 47, 0, time.UTC)
	if !ev.At.Equal(wantAt) {
		t.Errorf("at = %v, want %v", ev.At, wantAt)
	}
	var payload map[string]any
	if err := json.Unmarshal(ev.Payload, &payload); err != nil {
		t.Fatalf("unmarshal payload: %v", err)
	}
	if payload["event_kind"] != "title_added" {
		t.Errorf("payload event_kind = %v, want title_added", payload["event_kind"])
	}
}

// Pins the exact home-widget card JSON the strict decoder accepts.
func TestCardMarshalExactKeys(t *testing.T) {
	card := Card{
		Title: "Fresh Trailers",
		Rows: []CardRow{
			{Text: "Arrival (2016)", Sub: "Trailer ready to screen", TitleID: 1},
			{Text: "Dune"}, // no sub, no title_id: both keys must be omitted
		},
	}
	b, err := json.Marshal(card)
	if err != nil {
		t.Fatalf("marshal card: %v", err)
	}
	want := `{"title":"Fresh Trailers","rows":[{"text":"Arrival (2016)","sub":"Trailer ready to screen","title_id":1},{"text":"Dune"}]}`
	if string(b) != want {
		t.Fatalf("card json = %s, want %s", b, want)
	}
}

// The trailer manifest is a JSON array; unknown fields must be ignored.
func TestTrailerManifestUnknownFieldsIgnored(t *testing.T) {
	sample := `[{"tmdb_id":123,"title":"Test Movie","year":2024,"outcome":"downloaded","item_name":"test.mp4","file":"/tr/test.mp4","kind":"pick","added":"2026-11-20"}]`
	var entries []trailerEntry
	if err := json.Unmarshal([]byte(sample), &entries); err != nil {
		t.Fatalf("unmarshal manifest: %v", err)
	}
	if len(entries) != 1 {
		t.Fatalf("entries = %d, want 1", len(entries))
	}
	e := entries[0]
	if e.TmdbID != 123 || e.Title != "Test Movie" || e.Year != 2024 || e.Outcome != "downloaded" {
		t.Errorf("entry = %+v, want tmdb 123 / Test Movie / 2024 / downloaded", e)
	}
}
