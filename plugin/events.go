package main

import (
	"bufio"
	"bytes"
	"context"
	"encoding/json"
	"fmt"
	"io"
	"log"
	"os"
	"path/filepath"
	"strconv"
	"strings"
	"time"
)

// EventLine is one JSON line HolyArrs writes to the plugin's stdin.
type EventLine struct {
	Event    string          `json:"event"`
	ID       int64           `json:"id"`
	Delivery string          `json:"delivery"`
	At       time.Time       `json:"at"`
	Payload  json.RawMessage `json:"payload"`
}

const forwardTimeout = 10 * time.Minute

var landedPrompt = "HolyArrs event: %s. Content has landed in the library. (1) Check /workspace/media/pending-playback.json for waiting intents matching this title; if one matches and a controllable Jellyfin session exists, play it (jellyfin_play), mark the intent played, checkpoint its goal, and send exactly one notify_owner message. If no session is controllable, send one notify_owner message that it is ready and leave the intent waiting. (2) Update /workspace/media/trailer-manifest.json: mark matching queued entries downloaded and delete their trailer files."

var failedPrompt = "HolyArrs event: %s. A download failed or was turned down at import. Follow the holyarrs skill's failed-download playbook: read the reason (downloads tool + download detail StateReason), check HolyArrs' own retry state first and count it as the one re-search if already running, classify (bad release vs infrastructure). For a bad release use holyarrs_decide (turn_down) for needs-decision slots or holyarrs_download_remove with turn_down+search_again for download-level failures — one re-search per title per incident. Update any matching pending-playback intent; escalate to the owner with both reasons on a second failure."

// eventPrompts is the set of relevant events; anything else is skipped.
var eventPrompts = map[string]string{
	"library.import":         fmt.Sprintf(landedPrompt, "library.import"),
	"download.done":          fmt.Sprintf(landedPrompt, "download.done"),
	"request.available":      fmt.Sprintf(landedPrompt, "request.available"),
	"download.failed":        fmt.Sprintf(failedPrompt, "download.failed"),
	"download.rejected":      fmt.Sprintf(failedPrompt, "download.rejected"),
	"library.needs_decision": "HolyArrs event: library.needs_decision. Something is waiting on Needs a decision. List it with holyarrs_needs_decision, classify per the holyarrs skill, and decide (turn_down/search/import) only where the playbook clearly applies; otherwise notify the owner with the reason and leave it waiting.",
	"system.disk_low":        "HolyArrs event: system.disk_low. Report disk headroom to the owner with numbers from /api/v1/health/disks via notify_owner. Do not delete anything.",
	"missed":                 "HolyArrs event: missed — the bridge was down and some events were lost. Reconcile from scratch: check /workspace/media/pending-playback.json waiting intents against the library and Jellyfin, update /workspace/media/trailer-manifest.json queued entries that have landed, and fulfil or expire intents per the watcher rules. Notify the owner only about changes.",
}

// buildPrompt renders the agent prompt for a relevant event. The payload is
// truncated to 2048 bytes and appended. ok is false for irrelevant events.
func buildPrompt(event string, payload json.RawMessage) (string, bool) {
	base, ok := eventPrompts[event]
	if !ok {
		return "", false
	}
	var sb strings.Builder
	sb.WriteString(base)
	if p := bytes.TrimSpace(payload); len(p) > 0 {
		if len(p) > 2048 {
			p = p[:2048]
		}
		sb.WriteString("\nEvent payload: ")
		sb.Write(p)
	}
	return sb.String(), true
}

// dispatcher reads event lines, dedupes by id and forwards relevant events
// to the agent through a bounded pool of goroutines so the stdin reader is
// never blocked on slow work.
type dispatcher struct {
	last    int64
	dataDir string
	sem     chan struct{} // bounds in-flight forwards to 4
	forward func(ctx context.Context, sessionID, message string) error
}

func newDispatcher(dataDir string, forward func(ctx context.Context, sessionID, message string) error) *dispatcher {
	d := &dispatcher{dataDir: dataDir, sem: make(chan struct{}, 4), forward: forward}
	if dataDir != "" {
		if b, err := os.ReadFile(filepath.Join(dataDir, "last-event-id")); err == nil {
			if id, perr := strconv.ParseInt(strings.TrimSpace(string(b)), 10, 64); perr == nil {
				d.last = id
			}
		}
	}
	return d
}

// handleLine processes one stdin line. Missed notifications always forward
// (no dedupe); other events at or below the highest handled id are skipped.
func (d *dispatcher) handleLine(line []byte) error {
	var ev EventLine
	if err := json.Unmarshal(line, &ev); err != nil {
		return err
	}
	if ev.Event == "missed" {
		message, _ := buildPrompt("missed", ev.Payload)
		d.dispatch("plugin-event-missed", message)
		return nil
	}
	if ev.ID > 0 && ev.ID <= d.last {
		return nil
	}
	message, ok := buildPrompt(ev.Event, ev.Payload)
	if !ok {
		log.Printf("debug: skipping irrelevant event %s id=%d", ev.Event, ev.ID)
		if ev.ID > 0 && ev.ID > d.last {
			d.last = ev.ID
			d.persist()
		}
		return nil
	}
	d.dispatch(fmt.Sprintf("plugin-event-%d", ev.ID), message)
	if ev.ID > 0 {
		d.last = ev.ID
		d.persist()
	}
	return nil
}

// dispatch runs the forward in a goroutine bounded by the semaphore. If
// all slots are busy the event is dropped with a log line rather than
// blocking the stdin reader (HolyArrs would silently drop lines at its
// side instead; the stack's watcher reconciles anything missed).
// Failures are logged once; never a retry loop here.
func (d *dispatcher) dispatch(sessionID, message string) {
	select {
	case d.sem <- struct{}{}:
	default:
		log.Printf("forward queue full; dropping %s (watcher will reconcile)", sessionID)
		return
	}
	go func() {
		defer func() { <-d.sem }()
		ctx, cancel := context.WithTimeout(context.Background(), forwardTimeout)
		defer cancel()
		if err := d.forward(ctx, sessionID, message); err != nil {
			log.Printf("forward %s failed: %v", sessionID, err)
		}
	}()
}

// Wait blocks until every in-flight forward has completed.
func (d *dispatcher) Wait() {
	for i := 0; i < cap(d.sem); i++ {
		d.sem <- struct{}{}
	}
	for i := 0; i < cap(d.sem); i++ {
		<-d.sem
	}
}

// persist writes the highest handled id (tmp + rename, 0600) so a restart
// skips already-handled events.
func (d *dispatcher) persist() {
	if d.dataDir == "" {
		return
	}
	if err := os.MkdirAll(d.dataDir, 0700); err != nil {
		log.Printf("persist last-event-id: %v", err)
		return
	}
	path := filepath.Join(d.dataDir, "last-event-id")
	if err := os.WriteFile(path+".tmp", []byte(strconv.FormatInt(d.last, 10)), 0600); err != nil {
		log.Printf("persist last-event-id: %v", err)
		return
	}
	if err := os.Rename(path+".tmp", path); err != nil {
		log.Printf("persist last-event-id: %v", err)
	}
}

// readEvents scans stdin (1 MiB line buffer) and hands each line to the
// dispatcher. It returns on EOF or ctx cancellation.
func readEvents(ctx context.Context, in io.Reader, d *dispatcher) error {
	sc := bufio.NewScanner(in)
	sc.Buffer(make([]byte, 64*1024), 1<<20)
	for sc.Scan() {
		if err := ctx.Err(); err != nil {
			return err
		}
		line := bytes.TrimSpace(sc.Bytes())
		if len(line) == 0 {
			continue
		}
		if err := d.handleLine(line); err != nil {
			log.Printf("bad event line: %v", err)
		}
	}
	return sc.Err()
}
