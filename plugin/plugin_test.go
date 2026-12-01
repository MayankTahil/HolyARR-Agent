package main

import (
	"context"
	"encoding/json"
	"fmt"
	"sort"
	"strings"
	"sync"
	"testing"
)

func eventLine(event string, id int64) string {
	return fmt.Sprintf(`{"event":%q,"id":%d,"at":"2026-11-24T06:15:47Z","payload":{"title":"Arrival"}}`, event, id)
}

// Dedupe: ids 5,5,4,6 forward 5 and 6 only.
func TestDedupe(t *testing.T) {
	var mu sync.Mutex
	got := []int64{}
	d := newDispatcher("", func(_ context.Context, sessionID, _ string) error {
		id, err := parseSessionID(sessionID)
		if err != nil {
			t.Errorf("bad session id %q: %v", sessionID, err)
			return nil
		}
		mu.Lock()
		got = append(got, id)
		mu.Unlock()
		return nil
	})
	for _, l := range []string{
		eventLine("library.import", 5),
		eventLine("library.import", 5),
		eventLine("library.import", 4),
		eventLine("library.import", 6),
	} {
		if err := d.handleLine([]byte(l)); err != nil {
			t.Fatalf("handleLine: %v", err)
		}
	}
	d.Wait()
	sort.Slice(got, func(i, j int) bool { return got[i] < got[j] })
	if len(got) != 2 || got[0] != 5 || got[1] != 6 {
		t.Fatalf("forwarded ids = %v, want [5 6]", got)
	}
}

func parseSessionID(sessionID string) (int64, error) {
	const prefix = "plugin-event-"
	if !strings.HasPrefix(sessionID, prefix) {
		return 0, fmt.Errorf("missing prefix")
	}
	var id int64
	_, err := fmt.Sscanf(strings.TrimPrefix(sessionID, prefix), "%d", &id)
	return id, err
}

// Missed notifications always forward, no dedupe.
func TestMissedAlwaysForwards(t *testing.T) {
	sessions := []string{}
	d := newDispatcher("", func(_ context.Context, sessionID, _ string) error {
		sessions = append(sessions, sessionID)
		return nil
	})
	missed := `{"event":"missed","payload":{"after":4181}}`
	for i := 0; i < 2; i++ {
		if err := d.handleLine([]byte(missed)); err != nil {
			t.Fatalf("handleLine: %v", err)
		}
	}
	d.Wait()
	if len(sessions) != 2 || sessions[0] != "plugin-event-missed" || sessions[1] != "plugin-event-missed" {
		t.Fatalf("sessions = %v, want two plugin-event-missed", sessions)
	}
}

// Irrelevant events are not forwarded.
func TestIrrelevantNotForwarded(t *testing.T) {
	n := 0
	d := newDispatcher("", func(_ context.Context, _, _ string) error { n++; return nil })
	if err := d.handleLine([]byte(eventLine("library.add", 1))); err != nil {
		t.Fatalf("handleLine: %v", err)
	}
	d.Wait()
	if n != 0 {
		t.Fatalf("forwarded %d times, want 0", n)
	}
}

func TestBuildCard(t *testing.T) {
	entries := []trailerEntry{
		{Title: "Queued One", Year: 2020, Outcome: "queued", TitleID: 7},
		{Title: "In Library", Year: 2021, Outcome: "downloaded"},
		{Title: "Queued <Two>", Outcome: "queued", Reason: "owner's pick"},
	}
	card := buildCard(entries)
	if card.Title != "Fresh Trailers" {
		t.Fatalf("title = %q", card.Title)
	}
	if len(card.Rows) != 2 {
		t.Fatalf("rows = %d, want 2 (queued only): %+v", len(card.Rows), card.Rows)
	}
	r0, r1 := card.Rows[0], card.Rows[1]
	if r0.Text != "Queued One (2020)" || r0.Sub != "Trailer ready to screen" || r0.TitleID != 7 {
		t.Errorf("row0 = %+v", r0)
	}
	if r1.Text != "Queued Two" { // < and > stripped, no year
		t.Errorf("row1 text = %q, want Queued Two", r1.Text)
	}
	if r1.Sub != "owner's pick" { // reason wins over the default
		t.Errorf("row1 sub = %q", r1.Sub)
	}
	if r1.TitleID != 0 {
		t.Errorf("row1 title_id = %d, want 0 (omitted)", r1.TitleID)
	}
}

func TestBuildCardRowCap(t *testing.T) {
	entries := make([]trailerEntry, 0, 25)
	for i := 0; i < 25; i++ {
		entries = append(entries, trailerEntry{Title: fmt.Sprintf("T%02d", i), Outcome: "queued"})
	}
	if card := buildCard(entries); len(card.Rows) != 20 {
		t.Fatalf("rows = %d, want 20 (cap)", len(card.Rows))
	}
}

func TestBuildCardTextTruncation(t *testing.T) {
	long := strings.Repeat("a", 250)
	card := buildCard([]trailerEntry{{Title: long, Year: 2020, Outcome: "queued"}})
	if got := len([]rune(card.Rows[0].Text)); got != 200 {
		t.Fatalf("text runes = %d, want 200", got)
	}
}

// Each relevant event yields a prompt containing the event name and payload;
// an irrelevant event yields none.
func TestBuildPrompt(t *testing.T) {
	relevant := []string{
		"library.import", "download.done", "request.available",
		"download.failed", "download.rejected",
		"library.needs_decision", "system.disk_low", "missed",
	}
	payload := json.RawMessage(`{"title":"Arrival"}`)
	for _, ev := range relevant {
		msg, ok := buildPrompt(ev, payload)
		if !ok {
			t.Fatalf("%s: not marked relevant", ev)
		}
		if !strings.Contains(msg, ev) {
			t.Errorf("%s: message does not contain event name: %s", ev, msg)
		}
		if !strings.Contains(msg, `{"title":"Arrival"}`) {
			t.Errorf("%s: message does not contain payload: %s", ev, msg)
		}
	}
	if msg, ok := buildPrompt("library.add", payload); ok {
		t.Fatalf("library.add: should be irrelevant, got %q", msg)
	}
}

func TestBuildPromptPayloadTruncated(t *testing.T) {
	big := json.RawMessage(`{"blob":"` + strings.Repeat("x", 4096) + `"}`)
	msg, ok := buildPrompt("library.import", big)
	if !ok {
		t.Fatal("library.import not relevant")
	}
	idx := strings.Index(msg, "Event payload: ")
	if idx < 0 {
		t.Fatal("payload section missing")
	}
	p := msg[idx+len("Event payload: "):]
	if len(p) != 2048 {
		t.Fatalf("payload length = %d, want 2048", len(p))
	}
}
