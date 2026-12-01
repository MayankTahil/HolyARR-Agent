# Sprint: HolyArrs Plugin Bridge

**Branch:** `feature/holyarrs-plugin-bridge`  
**Goal:** Make HolyARR-Agent a first-class citizen of the HolyArrs plugin ecosystem — declared permissions, event-driven watcher, native home widget, and scoped REST key — without changing the agent's core Python/Node stack.

---

## Orientation

Read these files before writing any code. They define every contract this sprint touches.

| File | Why |
|---|---|
| `compose.yaml` | Service topology; `holyarrs` service env vars |
| `.env.example` | Full input contract; `HOLYARRS_API_KEY_SCOPES` is currently blank |
| `Dockerfile` | Multi-stage build; the plugin build stage slots in here |
| `scripts/seed-media-tasks.sh` | The two standing scheduled tasks; Epic 3 narrows the watcher |
| `scripts/media_check.py` | End-to-end verifier; Epic 2 adds a scope check here |
| `scripts/media_setup.py` | Guided setup wizard; Epic 2 patches the key-creation call |
| `pi/extensions/media.ts` | TypeScript tools the agent uses; Epic 5 adds a decisions tool |
| `pi/extensions/services.ts` | Scheduler/goal/dreaming tools |
| `src/agent_runtime/main.py` | Agent HTTP API server |

**HolyArrs plugin contracts (read from upstream before coding):**

```sh
# The canonical Go plugin example:
gh api "repos/HolyArrs/HolyArrs-Plugins/contents/plugins/tailscale/main.go" \
  --jq '.content' | base64 -d

# Full scope list:
gh api "repos/HolyArrs/HolyArrs-Plugins/contents/.github/scopes.json" \
  --jq '.content' | base64 -d

# Plugin API reference:
gh api "repos/HolyArrs/HolyArrs-Plugins/contents/docs/plugin-api.md" \
  --jq '.content' | base64 -d

# AI assistants guide:
gh api "repos/HolyArrs/HolyArrs-Plugins/contents/docs/for-ai-assistants.md" \
  --jq '.content' | base64 -d
```

---

## Environment variables the plugin receives

HolyArrs injects these into every plugin process at start. No others are passed.

| Variable | Value |
|---|---|
| `HOLYARRS_PLUGIN_TARGET` | HolyArrs local address, e.g. `http://127.0.0.1:6262` |
| `HOLYARRS_PLUGIN_TOKEN` | Per-start auth token; send as `Authorization: Bearer $TOKEN` |
| `HOLYARRS_PLUGIN_DATA` | Plugin data folder (read/write) |
| `HOME` | Same as `HOLYARRS_PLUGIN_DATA` |
| `HOLYARRS_PLUGIN_SETTING_AGENT_URL` | From `settings.agent_url` |
| `HOLYARRS_PLUGIN_SETTING_AGENT_TOKEN` | From `settings.agent_token` |
| `HOLYARRS_PLUGIN_NO_UDP` | Always `1` |
| `PATH`, `TZ` | Copied from HolyArrs |

The plugin calls HolyArrs at `$HOLYARRS_PLUGIN_TARGET` with `Authorization: Bearer $HOLYARRS_PLUGIN_TOKEN`. Only routes covered by its approved `access.actions` answer; everything else is 403.

---

## Hook protocol

```
# Subscribe and receive events:
GET $HOLYARRS_PLUGIN_TARGET/api/v1/plugin-hooks/<hook>
Authorization: Bearer $HOLYARRS_PLUGIN_TOKEN

# Long-polls. HolyArrs holds the connection until a work item arrives,
# then returns HTTP 200 with a JSON body. On timeout (or if nothing is
# pending) it returns 204 No Content. The plugin reconnects immediately.
# On work, the plugin POSTs its response to the same path with the
# work item ID appended:
POST $HOLYARRS_PLUGIN_TARGET/api/v1/plugin-hooks/<hook>/<work-id>
Authorization: Bearer $HOLYARRS_PLUGIN_TOKEN
Content-Type: application/json
{ ... response body ... }
```

The exact response bodies for `alerts.events.subscribe` and
`pages.home-widget` are **not in the public docs**. Before implementing those
handlers, read the HolyArrs source:

```sh
# Find hook handler shapes in the HolyArrs Go source:
gh api "repos/HolyArrs/HolyArrs/git/trees/main?recursive=1" \
  --jq '.tree[] | select(.path | test("plugin|hook")) | .path'
# Then read the relevant files. The event shape and widget response
# format live in the route handlers for /api/v1/plugin-hooks/*.
```

Do not guess the response format. Read the source, write a one-file
`plugin/discovery_test.go` with the discovered shapes as Go structs,
and reference those structs in `hooks.go` and `widget.go`.

---

## Epic 1 — Plugin Manifest and Go Bridge

**New directory:** `plugin/`

### 1.1 `plugin/holyarrs-plugin.json`

Based on the Tailscale plugin manifest. Field rules are in
`HolyArrs-Plugins/docs/plugin-api.md` under "Settings" and the
`plugin.schema.json` in that repo.

```json
{
  "id": "holyarr-agent",
  "name": "HolyArrs Agent",
  "version": "0.1.0",
  "author": "HolyARR-Agent",
  "description": "Conversational AI concierge for HolyArrs + Jellyfin. Ask it anything about your media. It remembers your taste, handles downloads, controls the TV and curates a nightly trailer shelf.",
  "long_description": "HolyArrs Agent is a natural-language interface to this HolyArrs installation. It runs as a companion stack and connects back through this plugin to receive real-time events (download completed, file imported) and serve a Fresh Trailers home widget. Set Agent API URL to the agent container's address on your Docker network (default http://agent:8787) and paste the AGENT_API_TOKEN from your .env file.",
  "how_it_works": [
    "Install the agent stack (see the HolyARR-Agent README).",
    "Install this plugin and enter the Agent API URL and token from your .env.",
    "Allow the agent hostname as a custom network host in the plugin's Network settings.",
    "The agent now receives HolyArrs events instantly and shows a Fresh Trailers widget on your home page."
  ],
  "category": "Assistant",
  "licence": "MIT",
  "repo": "https://github.com/MayankTahil/HolyARR-Agent",
  "support_url": "https://github.com/MayankTahil/HolyARR-Agent/issues",
  "access": {
    "hosts": [],
    "folders": [],
    "actions": [
      "alerts.events.subscribe",
      "alerts.read",
      "downloads.decisions.change",
      "downloads.decisions.read",
      "downloads.read",
      "downloads.search.change",
      "library.read",
      "media-servers.read",
      "pages.home-widget",
      "requests.change",
      "requests.read",
      "system.health.read"
    ]
  },
  "settings": [
    {
      "key": "agent_url",
      "label": "Agent API URL",
      "type": "text",
      "default": "http://agent:8787",
      "help": "Internal address of the agent container. Add this hostname as a custom network host below."
    },
    {
      "key": "agent_token",
      "label": "Agent API token",
      "type": "secret",
      "help": "AGENT_API_TOKEN from your .env file."
    }
  ],
  "min_app_version": "1.3.13"
}
```

**Important:** `access.hosts` is empty because the agent address is LAN,
not an internet host. The owner must add it as a custom host in the plugin's
Network settings UI after install. Document this in `docs/install.md` (see
Epic 2).

### 1.2 `plugin/go.mod`

```
module github.com/MayankTahil/holyarr-agent-plugin

go 1.23

require (
    // no external dependencies — stdlib only
)
```

No third-party imports. The Tailscale plugin is a poor size guide (it has
tailscale as a dependency); keep this bridge to stdlib.

### 1.3 `plugin/main.go`

```go
// Command holyarr-agent-plugin is the HolyArrs bridge plugin for the
// HolyARR-Agent companion stack. It subscribes to HolyArrs events and
// forwards them to the agent API, and serves the Fresh Trailers home widget.
package main

import (
	"log"
	"os"
	"os/signal"
	"syscall"
	"time"
)

const (
	envTarget     = "HOLYARRS_PLUGIN_TARGET"
	envToken      = "HOLYARRS_PLUGIN_TOKEN"
	envData       = "HOLYARRS_PLUGIN_DATA"
	envAgentURL   = "HOLYARRS_PLUGIN_SETTING_AGENT_URL"
	envAgentToken = "HOLYARRS_PLUGIN_SETTING_AGENT_TOKEN"
)

func main() {
	target := os.Getenv(envTarget)
	token := os.Getenv(envToken)
	agentURL := os.Getenv(envAgentURL)
	agentToken := os.Getenv(envAgentToken)

	if target == "" {
		log.Fatalf("%s is not set", envTarget)
	}
	if token == "" {
		log.Fatalf("%s is not set", envToken)
	}
	if agentURL == "" {
		log.Printf("WARNING: %s is not configured; event forwarding disabled", envAgentURL)
	}

	ac := &agentClient{url: agentURL, token: agentToken}
	hc := &holyarrsClient{target: target, token: token}

	done := make(chan struct{})
	go runEventSubscriber(hc, ac, done)
	go runWidgetHook(hc, done)

	sig := make(chan os.Signal, 1)
	signal.Notify(sig, syscall.SIGTERM, syscall.SIGINT)
	<-sig
	log.Println("shutting down")
	close(done)
	time.Sleep(2 * time.Second) // allow in-flight requests to finish
}
```

### 1.4 `plugin/client.go`

```go
package main

import (
	"bytes"
	"context"
	"encoding/json"
	"fmt"
	"io"
	"net/http"
	"time"
)

// holyarrsClient calls the HolyArrs plugin API.
type holyarrsClient struct {
	target string
	token  string
	http   http.Client
}

func (c *holyarrsClient) do(ctx context.Context, method, path string, body any) (*http.Response, error) {
	var r io.Reader
	if body != nil {
		b, err := json.Marshal(body)
		if err != nil {
			return nil, err
		}
		r = bytes.NewReader(b)
	}
	req, err := http.NewRequestWithContext(ctx, method, c.target+path, r)
	if err != nil {
		return nil, err
	}
	req.Header.Set("Authorization", "Bearer "+c.token)
	if body != nil {
		req.Header.Set("Content-Type", "application/json")
	}
	return c.http.Do(req)
}

// poll issues a long-poll GET for the given hook and decodes the response.
// Returns (nil, nil) on 204 No Content (nothing pending).
func (c *holyarrsClient) poll(ctx context.Context, hook string) (json.RawMessage, string, error) {
	// Timeout must be longer than HolyArrs' hold period (discover from source).
	ctx, cancel := context.WithTimeout(ctx, 90*time.Second)
	defer cancel()
	resp, err := c.do(ctx, http.MethodGet, "/api/v1/plugin-hooks/"+hook, nil)
	if err != nil {
		return nil, "", err
	}
	defer resp.Body.Close()
	if resp.StatusCode == http.StatusNoContent {
		return nil, "", nil
	}
	if resp.StatusCode != http.StatusOK {
		body, _ := io.ReadAll(io.LimitReader(resp.Body, 4096))
		return nil, "", fmt.Errorf("hook %s: status %d: %s", hook, resp.StatusCode, body)
	}
	// DISCOVER: read the HolyArrs source for the envelope shape.
	// Expected: {"id":"<work-id>", "data":{...hook-specific payload...}}
	// Until confirmed, decode into a raw envelope and extract the id.
	var envelope struct {
		ID   string          `json:"id"`
		Data json.RawMessage `json:"data"`
	}
	if err := json.NewDecoder(resp.Body).Decode(&envelope); err != nil {
		return nil, "", fmt.Errorf("hook %s decode: %w", hook, err)
	}
	return envelope.Data, envelope.ID, nil
}

// ack posts a response to a completed hook work item.
func (c *holyarrsClient) ack(ctx context.Context, hook, workID string, response any) error {
	resp, err := c.do(ctx, http.MethodPost,
		"/api/v1/plugin-hooks/"+hook+"/"+workID, response)
	if err != nil {
		return err
	}
	resp.Body.Close()
	if resp.StatusCode/100 != 2 {
		return fmt.Errorf("ack %s/%s: status %d", hook, workID, resp.StatusCode)
	}
	return nil
}

// agentClient calls the HolyARR-Agent API.
type agentClient struct {
	url   string
	token string
	http  http.Client
}

// chat sends a message to the agent and returns its answer.
func (a *agentClient) chat(ctx context.Context, message, sessionID string) (string, error) {
	if a.url == "" || a.token == "" {
		return "", fmt.Errorf("agent not configured")
	}
	body := map[string]any{"message": message, "session_id": sessionID}
	b, _ := json.Marshal(body)
	req, err := http.NewRequestWithContext(ctx, http.MethodPost, a.url+"/v1/chat", bytes.NewReader(b))
	if err != nil {
		return "", err
	}
	req.Header.Set("Authorization", "Bearer "+a.token)
	req.Header.Set("Content-Type", "application/json")
	resp, err := a.http.Do(req)
	if err != nil {
		return "", err
	}
	defer resp.Body.Close()
	var result struct {
		Answer string `json:"answer"`
	}
	if err := json.NewDecoder(resp.Body).Decode(&result); err != nil {
		return "", err
	}
	return result.Answer, nil
}
```

### 1.5 `plugin/hooks.go`

```go
package main

import (
	"context"
	"encoding/json"
	"log"
	"time"
)

// DISCOVER: read HolyArrs source for the exact fields in an alerts.events
// payload. The fields below are based on the alerts scope names; verify
// against the route handler for /api/v1/plugin-hooks/alerts.events.subscribe.
type alertEvent struct {
	Type    string          `json:"type"`    // e.g. "library.added", "downloads.imported"
	Payload json.RawMessage `json:"payload"` // event-specific data
}

// runEventSubscriber long-polls alerts.events.subscribe and forwards
// relevant events to the agent via /v1/chat.
func runEventSubscriber(hc *holyarrsClient, ac *agentClient, done <-chan struct{}) {
	const hook = "alerts.events.subscribe"
	backoff := 2 * time.Second
	for {
		select {
		case <-done:
			return
		default:
		}
		ctx, cancel := context.WithCancel(context.Background())
		go func() { <-done; cancel() }()

		data, workID, err := hc.poll(ctx, hook)
		cancel()
		if err != nil {
			log.Printf("event poll error (retrying in %s): %v", backoff, err)
			select {
			case <-done:
				return
			case <-time.After(backoff):
			}
			backoff = min(backoff*2, 60*time.Second)
			continue
		}
		backoff = 2 * time.Second

		if data == nil || workID == "" {
			// 204 No Content — nothing pending, reconnect immediately.
			continue
		}

		var event alertEvent
		if err := json.Unmarshal(data, &event); err != nil {
			log.Printf("event decode error: %v", err)
			continue
		}

		if !isMediaEvent(event.Type) {
			// Acknowledge non-media events immediately without forwarding.
			_ = hc.ack(context.Background(), hook, workID, map[string]any{"handled": false})
			continue
		}

		log.Printf("media event: %s", event.Type)
		message := buildEventMessage(event)
		fwdCtx, fwdCancel := context.WithTimeout(context.Background(), 1800*time.Second)
		_, err = ac.chat(fwdCtx, message, "plugin-event-"+workID[:8])
		fwdCancel()
		if err != nil {
			log.Printf("agent forward error for event %s: %v", workID, err)
		}

		ackCtx, ackCancel := context.WithTimeout(context.Background(), 10*time.Second)
		_ = hc.ack(ackCtx, hook, workID, map[string]any{"handled": true})
		ackCancel()
	}
}

// isMediaEvent returns true for event types the agent needs to act on.
// DISCOVER: replace these type strings with the exact values from the
// HolyArrs source (the route handler for alerts.events.subscribe).
func isMediaEvent(t string) bool {
	switch t {
	case "library.added",       // file imported into library
		"downloads.imported",    // download client finished and HolyArrs imported
		"downloads.failed",      // download failed (bad release, unpack error)
		"requests.fulfilled":    // a user request is now in the library
		return true
	}
	return false
}

// buildEventMessage constructs the agent prompt for a media event.
// Keep these prompts short — the agent has full access to HolyArrs state;
// it only needs to know what just changed.
func buildEventMessage(event alertEvent) string {
	switch event.Type {
	case "library.added", "downloads.imported", "requests.fulfilled":
		return "HolyArrs event: a download has completed and been imported into the library. " +
			"Check /workspace/media/pending-playback.json for play-when-ready intents matching " +
			"this new content and fulfil or update them. If a matching intent exists and a " +
			"controllable Jellyfin session is available, play it now and send one notify_owner " +
			"message. If no session is available, send one notify_owner message that the content " +
			"is ready. Event data: " + string(event.Payload)
	case "downloads.failed":
		return "HolyArrs event: a download failed. " +
			"Read the failure reason from the downloads tool, classify it (bad release vs " +
			"infrastructure failure), and if it was a bad release, follow the holyarrs skill's " +
			"failed-download playbook: submit a reject decision via the downloads_decision tool " +
			"to trigger a re-pick. Update any matching pending-playback intent. " +
			"Event data: " + string(event.Payload)
	default:
		return "HolyArrs event: " + event.Type + ". Data: " + string(event.Payload)
	}
}

func min(a, b time.Duration) time.Duration {
	if a < b {
		return a
	}
	return b
}
```

### 1.6 `plugin/widget.go`

```go
package main

import (
	"context"
	"encoding/json"
	"io"
	"log"
	"net/http"
	"os"
	"path/filepath"
	"time"
)

// trailerManifest is the shape written by the nightly curation task at
// /workspace/media/trailer-manifest.json. Only the fields needed for the
// widget are decoded here.
type trailerEntry struct {
	TmdbID  int    `json:"tmdb_id"`
	Title   string `json:"title"`
	Year    int    `json:"year"`
	Outcome string `json:"outcome"` // "downloaded", "queued", "failed"
}

// DISCOVER: before implementing the POST response body, read the HolyArrs
// source for the pages.home-widget hook handler. Find the route that serves
// plugin widget requests and the struct it unmarshals the response into.
// The widget response type is likely something like:
//   { "items": [{"id":"...","title":"...","tmdb_id":...,"poster_url":"..."}] }
// Verify this before shipping. Write the confirmed struct here.
type widgetItem struct {
	ID       string `json:"id"`
	Title    string `json:"title"`
	TmdbID   int    `json:"tmdb_id"`
	PosterURL string `json:"poster_url,omitempty"`
}

type widgetResponse struct {
	// DISCOVER: exact field names and nesting from HolyArrs source.
	Items []widgetItem `json:"items"`
}

// runWidgetHook serves Fresh Trailers data as a HolyArrs home widget by
// long-polling the pages.home-widget hook.
func runWidgetHook(hc *holyarrsClient, done <-chan struct{}) {
	const hook = "pages.home-widget"
	manifestPath := filepath.Join(os.Getenv("HOLYARRS_PLUGIN_DATA"), "trailer-manifest.json")

	backoff := 2 * time.Second
	for {
		select {
		case <-done:
			return
		default:
		}
		ctx, cancel := context.WithCancel(context.Background())
		go func() { <-done; cancel() }()

		_, workID, err := hc.poll(ctx, hook)
		cancel()
		if err != nil {
			log.Printf("widget poll error (retrying in %s): %v", backoff, err)
			select {
			case <-done:
				return
			case <-time.After(backoff):
			}
			backoff = min(backoff*2, 60*time.Second)
			continue
		}
		backoff = 2 * time.Second

		if workID == "" {
			continue
		}

		response := buildWidgetResponse(manifestPath)
		ackCtx, cancel := context.WithTimeout(context.Background(), 10*time.Second)
		if err := hc.ack(ackCtx, hook, workID, response); err != nil {
			log.Printf("widget ack error: %v", err)
		}
		cancel()
	}
}

func buildWidgetResponse(manifestPath string) widgetResponse {
	data, err := os.ReadFile(manifestPath)
	if err != nil {
		log.Printf("widget: manifest not readable (%v), returning empty", err)
		return widgetResponse{}
	}
	var entries []trailerEntry
	if err := json.Unmarshal(data, &entries); err != nil {
		log.Printf("widget: manifest parse error: %v", err)
		return widgetResponse{}
	}
	var items []widgetItem
	for _, e := range entries {
		if e.Outcome != "downloaded" {
			continue
		}
		items = append(items, widgetItem{
			ID:    fmt.Sprintf("trailer-%d", e.TmdbID),
			Title: e.Title,
			TmdbID: e.TmdbID,
		})
	}
	return widgetResponse{Items: items}
}

// fetchManifestFromAgent fetches the trailer manifest via the agent's
// /workspace volume. This is an alternative to reading the shared file
// directly; use whichever the Compose mount topology supports.
func fetchManifestFromAgent(agentURL, agentToken string) ([]trailerEntry, error) {
	req, _ := http.NewRequestWithContext(context.Background(), http.MethodGet,
		agentURL+"/v1/trailer-manifest", nil)
	req.Header.Set("Authorization", "Bearer "+agentToken)
	resp, err := http.DefaultClient.Do(req)
	if err != nil {
		return nil, err
	}
	defer resp.Body.Close()
	var entries []trailerEntry
	return entries, json.NewDecoder(io.LimitReader(resp.Body, 1<<20)).Decode(&entries)
}
```

**Note on the manifest path:** the Go plugin runs inside HolyArrs'
container. It cannot read the agent's Docker volume directly. Two options:
(a) mount the workspace volume as a plugin folder via `access.folders` —
add `{"name":"workspace","mode":"read","why":"Read the trailer manifest","required":false}`
to the manifest, then use `HOLYARRS_PLUGIN_FOLDER_WORKSPACE`; or (b) add a
`GET /v1/trailer-manifest` endpoint to the agent's HTTP server and call it
via `agentURL`. Option (a) is simpler. Option (b) requires a 10-line change
to `src/agent_runtime/main.py`. Decide based on whether the workspace volume
is on the same host as HolyArrs (it always is in the standard Compose stack).

**Use option (a).** Add `access.folders` to `holyarrs-plugin.json`:

```json
"folders": [
  {
    "name": "workspace",
    "mode": "read",
    "why": "Read the trailer manifest from the agent workspace",
    "required": false
  }
]
```

Then use `os.Getenv("HOLYARRS_PLUGIN_FOLDER_WORKSPACE")` in
`buildWidgetResponse` instead of `HOLYARRS_PLUGIN_DATA`.

### 1.7 Dockerfile — plugin build stage

Add before the `FROM dependencies AS base` line:

```dockerfile
FROM golang:1.23-bookworm AS plugin-build
WORKDIR /plugin
COPY plugin/go.mod plugin/go.sum ./
RUN go mod download
COPY plugin/ .
RUN CGO_ENABLED=0 GOOS=linux GOARCH=amd64 go build -trimpath -ldflags="-s -w" \
      -o /out/holyarr-agent-plugin-amd64 .
RUN CGO_ENABLED=0 GOOS=linux GOARCH=arm64 go build -trimpath -ldflags="-s -w" \
      -o /out/holyarr-agent-plugin-arm64 .
RUN CGO_ENABLED=0 GOOS=linux GOARCH=arm GOARM=7 go build -trimpath -ldflags="-s -w" \
      -o /out/holyarr-agent-plugin-armv7 .
```

### 1.8 `compose.yaml` — plugin installer service

Add to `services:`, after `holyarrs:`:

```yaml
  plugin-install:
    image: media-agent:local
    build:
      context: .
      target: plugin-build
    entrypoint: ["/bin/sh", "-c"]
    command:
      - |
        set -e
        ARCH=$(uname -m)
        case "$ARCH" in
          x86_64)  BIN=/out/holyarr-agent-plugin-amd64 ;;
          aarch64) BIN=/out/holyarr-agent-plugin-arm64 ;;
          armv7l)  BIN=/out/holyarr-agent-plugin-armv7 ;;
          *)       echo "unsupported arch: $ARCH"; exit 1 ;;
        esac
        DEST=/config/plugins/holyarr-agent/data
        mkdir -p "$DEST"
        cp "$BIN" "$DEST/holyarr-agent-plugin"
        cp /plugin/holyarrs-plugin.json "$DEST/"
        echo "Plugin binary installed to $DEST"
    volumes:
      - holyarrs-config:/config
    networks: [backend]
    restart: "no"
    profiles: ["install-plugin"]
```

Run with `docker compose --profile install-plugin run --rm plugin-install`
after building. This copies the binary into the HolyArrs config volume where
HolyArrs can find and load it as a developer plugin.

### 1.9 Verification for Epic 1

```sh
# Build the plugin for your host arch and confirm it starts cleanly:
cd plugin
go build -o /tmp/holyarr-agent-plugin .
HOLYARRS_PLUGIN_TARGET=http://localhost:9999 \
HOLYARRS_PLUGIN_TOKEN=test \
HOLYARRS_PLUGIN_SETTING_AGENT_URL= \
  /tmp/holyarr-agent-plugin
# Expected: logs "agent not configured" warning, then blocks cleanly.
# No panics, no missing-env exits.

# Run Go tests:
go test ./...

# Validate the manifest schema:
gh api "repos/HolyArrs/HolyArrs-Plugins/contents/.github/scripts/check.py" \
  --jq '.content' | base64 -d > /tmp/check.py
python3 /tmp/check.py --src plugin/holyarrs-plugin.json
# Expected: no errors.
```

---

## Epic 2 — Scope Enumeration

### 2.1 `.env.example`

Replace the existing `HOLYARRS_API_KEY_SCOPES=` comment block (lines 51–52)
with:

```
# When using headless bootstrap (./agent setup), the REST API key is created
# with exactly these scopes — minimum privilege for all agent operations.
# HOLYARRS_API_KEY_SCOPES=library.read,requests.read,requests.change,downloads.read,downloads.search.change,downloads.decisions.read,downloads.decisions.change,media-servers.read,system.health.read
```

Uncomment the variable; keep the existing comment explaining the headless
bootstrap context.

### 2.2 `scripts/media_setup.py`

Find the section that calls the HolyArrs API to create the REST key
(look for the POST to `/api/v1/keys` or similar). Add `scopes` to the
request body. The exact field name must be verified against the HolyArrs
1.3.13 OpenAPI schema:

```sh
# Find the key-creation endpoint shape in HolyArrs source:
gh api "repos/HolyArrs/HolyArrs/git/trees/main?recursive=1" \
  --jq '.tree[] | select(.path | test("key|api")) | .path' | head -20
```

Expected change in `media_setup.py` (adjust to actual field name):

```python
# Before:
payload = {"name": "Agent REST key", "permissions": ["read", "write"]}

# After:
AGENT_SCOPES = [
    "library.read",
    "requests.read",
    "requests.change",
    "downloads.read",
    "downloads.search.change",
    "downloads.decisions.read",
    "downloads.decisions.change",
    "media-servers.read",
    "system.health.read",
]
payload = {"name": "Agent REST key", "permissions": ["read", "write"],
           "scopes": AGENT_SCOPES}
```

Also write the scope list to `.env` after key creation:

```python
env_lines.append(f"HOLYARRS_API_KEY_SCOPES={','.join(AGENT_SCOPES)}")
```

### 2.3 `scripts/media_check.py`

After the existing "HolyArrs answers on its REST API" check (around line 80),
add a scope verification block:

```python
REQUIRED_SCOPES = {
    "library.read", "requests.read", "requests.change",
    "downloads.read", "downloads.search.change",
    "downloads.decisions.read", "downloads.decisions.change",
    "media-servers.read", "system.health.read",
}

def check_api_scopes(holyarrs_url, api_key):
    # DISCOVER: find the HolyArrs endpoint that returns the current key's
    # scopes. Likely GET /api/v1/keys/current or similar. If no such
    # endpoint exists, skip this check and document that scope verification
    # is manual.
    status, body = http("GET", f"{holyarrs_url}/api/v1/keys/current",
                        headers={"X-Api-Key": api_key})
    if status == 404:
        report(True, "API key scope check", "endpoint not available; verify scopes manually", warn=True)
        return
    if status != 200:
        report(False, "API key scope check", f"status {status}")
        return
    actual = set(body.get("scopes", []))
    missing = REQUIRED_SCOPES - actual
    if missing:
        report(False, "API key scopes", f"missing: {', '.join(sorted(missing))}")
    else:
        report(True, "API key scopes", f"{len(actual)} scopes confirmed")
```

Call `check_api_scopes(holyarrs_url, api_key)` after the existing HolyArrs
REST check in `main()`.

### 2.4 `docs/install.md`

Add a "Minimum REST API key scopes" section listing each scope and a
one-sentence reason. If `docs/install.md` does not exist, create it. Format:

```markdown
## Minimum REST API key scopes

The agent's REST API key (`HOLYARRS_API_KEY`) requires these scopes:

| Scope | Used for |
|---|---|
| `library.read` | Browse library for curation and status checks |
| `requests.read` | List current requests in the watcher task |
| `requests.change` | Make download requests on behalf of the owner |
| `downloads.read` | Check download status and failure reasons |
| `downloads.search.change` | Trigger a re-pick after a bad release |
| `downloads.decisions.read` | Read pending download decisions |
| `downloads.decisions.change` | Submit reject/re-pick decisions |
| `media-servers.read` | Check Jellyfin connection health |
| `system.health.read` | Backend health before media actions |

`./agent setup` creates this key with exactly these scopes automatically.
For a manual install, create the key in **Settings → API** and tick these
permissions.
```

### 2.5 Verification for Epic 2

```sh
# After running ./agent media-check, the new scope check should appear:
./agent media-check
# Expected new line: [PASS] API key scopes — 9 scopes confirmed
# (or [WARN] if the endpoint doesn't exist yet in HolyArrs 1.3.13)
```

---

## Epic 3 — Event-Driven Watcher

**Goal:** Remove ask-completion polling from the 15-minute watcher task.
The Go bridge (Epic 1) now handles download-completed events in real time.
The watcher becomes narrower: only deadline enforcement and play-when-ready
when no session was available at event time.

### 3.1 `scripts/seed-media-tasks.sh`

Replace the "Ask completion watcher" `seed` call. The new prompt removes
the polling section entirely and focuses on deadline management:

```sh
seed "Play-when-ready watcher" "{\"action\":\"create\",\"task\":{\"name\":\"Play-when-ready watcher\",\"prompt\":\"Check /workspace/media/pending-playback.json for entries with state=waiting that have passed their deadline or that landed in the library but could not play because no session was available at event time. For each: call backend_status first. If past deadline, set state=expired, checkpoint the linked goal as blocked with the reason (not downloaded, backend down, or no session ever appeared), and send exactly one notify_owner message explaining why. For entries where the content is in Jellyfin but state=waiting (session was not available when the event arrived): if a controllable session is now available, play it, set state=played, checkpoint the goal, and send one notify_owner message. Do not poll HolyArrs for completed asks — the plugin bridge handles that in real time. End silently if nothing changed.\",\"schedule\":\"*/15 * * * *\",\"timezone\":\"$TZ_NAME\"}}"
```

The nightly curation task (`seed "Nightly trailer curation"`) is unchanged.

### 3.2 Verification for Epic 3

```sh
# After re-running seed (idempotent for existing task names):
./agent schedule '{"action":"list"}'
# Expected: "Ask completion watcher" is gone; "Play-when-ready watcher"
# and "Nightly trailer curation" remain.
# If the old watcher still exists, delete it first:
./agent schedule '{"action":"delete","id":"<old-id>"}'
./agent media-seed
```

---

## Epic 4 — Fresh Trailers Home Widget

This epic depends on schema discovery (see `plugin/widget.go` above).
Complete the discovery step before writing the production handler.

### 4.1 Schema discovery (do this first)

```sh
# Find the pages.home-widget hook handler in HolyArrs source:
gh api "repos/HolyArrs/HolyArrs/git/trees/main?recursive=1" \
  --jq '.tree[] | select(.path | test("widget|home.widget|page")) | .path'

# Read the relevant handler file. Find the struct it decodes the plugin
# response into. That struct's JSON tags are the response format.
# Write it into plugin/widget.go as widgetResponse and widgetItem.
```

### 4.2 `plugin/widget.go` — fill in discovered types

Replace the `// DISCOVER` comment blocks with the confirmed structs from
the HolyArrs source. Add a `fmt` import to `widget.go` for the
`fmt.Sprintf` in `buildWidgetResponse`.

### 4.3 `compose.yaml` — workspace folder for the plugin

The Go bridge needs to read `/workspace/media/trailer-manifest.json`.
Since the plugin runs inside HolyArrs' container, make the workspace volume
available to HolyArrs:

```yaml
  holyarrs:
    # ... existing fields ...
    volumes:
      - holyarrs-config:/config
      - ${MEDIA_HOST_ROOT:-./media-data}:/data/media
      - ./.secrets:/run/secrets:ro
      - ${WORK_DIR:-./work}:/workspace:ro   # <-- add this line
```

The plugin's `access.folders` entry references the `workspace` folder. The
owner approves it once in **Settings → Plugins → HolyArrs Agent → Folders**.
The setup wizard (`media_setup.py`) documents this as a manual step.

### 4.4 Verification for Epic 4

```sh
# Write a minimal trailer-manifest.json into the workspace:
mkdir -p ./work/media
cat > ./work/media/trailer-manifest.json << 'EOF'
[{"tmdb_id":123,"title":"Test Movie","year":2024,"outcome":"downloaded"}]
EOF

# Build the plugin and run it pointing at a live HolyArrs instance:
cd plugin && go build -o /tmp/holyarr-agent-plugin .
HOLYARRS_PLUGIN_TARGET=http://localhost:6262 \
HOLYARRS_PLUGIN_TOKEN=<your-ai-key> \
HOLYARRS_PLUGIN_FOLDER_WORKSPACE=./work \
  /tmp/holyarr-agent-plugin &

# Check HolyArrs home page for the widget.
# If not visible: check that pages.home-widget is in access.actions
# and that the owner approved the plugin.
```

---

## Epic 5 — Decisions Workflow Integration

Replace direct `downloads.search.change` calls in failed-download handling
with the HolyArrs decisions API. The agent now submits a decision (reject
this release, trigger re-pick) rather than calling the search endpoint itself.

### 5.1 Discover the decisions API shape

```sh
# Find the downloads/decisions endpoint in HolyArrs source:
gh api "repos/HolyArrs/HolyArrs/git/trees/main?recursive=1" \
  --jq '.tree[] | select(.path | test("decision")) | .path'
# Read the handler. Expected shape (verify):
# POST /api/v1/downloads/<download-id>/decision
# { "action": "re-search", "reason": "bad release: unpack failed" }
```

### 5.2 `pi/extensions/media.ts` — add `holyarrs_decision` tool

Add after the `holyarrs_asks` tool definition (around line 97):

```typescript
  pi.registerTool(defineTool({
    name: "holyarrs_decision", label: "Submit a download decision",
    description: "Submit a decision for a HolyArrs download: re-search (reject this release and trigger a new pick) or accept (keep it as-is). Use re-search after a confirmed bad release (unpack failure, corrupt file, wrong content). Check the download's StateReason first with the downloads tool. Do not re-search infrastructure failures (Usenet outage, downloader unavailable) — those resolve themselves. Submitting re-search is the first action; it queues the re-pick in HolyArrs. Wait for the next event or watcher tick to confirm the new download started.",
    parameters: Type.Object({
      download_id: Type.String({ description: "HolyArrs download ID from the downloads tool" }),
      action: Type.Union([Type.Literal("re-search"), Type.Literal("accept")]),
      reason: Type.String({ minLength: 1, maxLength: 500, description: "Brief reason for the decision, stored in HolyArrs history" }),
    }, { additionalProperties: false }),
    async execute(_id, params, signal) {
      // DISCOVER: replace path and body shape with values from HolyArrs source.
      return textResult(await fetchJson(
        HOLYARRS(),
        `/api/v1/downloads/${params.download_id}/decision`,
        holyarrsHeaders(),
        { method: "POST", body: JSON.stringify({ action: params.action, reason: params.reason }) },
        signal,
      ));
    },
  }));
```

### 5.3 Update the holyarrs skill

The skill text (look in `pi/skills/holyarrs/` or the reviewed skills volume)
has a failed-download playbook. Find the sentence that describes calling a
re-search and update it to describe using `holyarrs_decision` instead:

**Before (find this text):**
> "For a bad release, trigger one re-search using the downloads search tool"

**After:**
> "For a bad release (unpack failure, corrupt file, wrong content), call `holyarrs_decision` with action `re-search` and the failure reason. HolyArrs will re-pick and queue a new download. Do not call `holyarrs_decision` for infrastructure failures — wait for the downloader to recover instead."

### 5.4 `plugin/hooks.go` — update the failed-download event handler

The `buildEventMessage` function already references a `downloads_decision`
tool. After completing 5.2, update the message to match the actual tool name
`holyarrs_decision`.

### 5.5 Verification for Epic 5

```sh
# In a live stack, trigger a failed download and confirm the agent uses
# holyarrs_decision rather than the downloads search endpoint.
# Check HolyArrs History — the decision should appear as "By AI".
# If the decisions endpoint shape is wrong, the tool will return a 404
# or 400; fix the path/body in media.ts.
```

---

## Epic 6 — Version Bump Policy

### 6.1 `docs/upgrade.md`

Create this file:

```markdown
# Upgrading HolyArrs

This stack pins HolyArrs to a specific version in `compose.yaml`. Do not
change the pin without following this process.

## When to re-baseline

Re-baseline when any of the following changes in a new HolyArrs release:

| Trigger | Why |
|---|---|
| MCP tool set changes | `media_check.py` verifies the exact 7 tools; a rename or removal will fail the check |
| A scope in `HOLYARRS_API_KEY_SCOPES` is renamed or removed | REST calls will get 403 |
| `min_app_version` in `plugin/holyarrs-plugin.json` requires a bump | The plugin will refuse to load |
| A REST endpoint used in `pi/extensions/media.ts` changes shape | Tools will return errors |

Patch releases (1.3.x → 1.3.y) are safe to take without re-baselining
unless the CHANGELOG lists an API change. Minor releases (1.3 → 1.4) always
require a re-baseline review.

## How to re-baseline

1. Read the CHANGELOG from the pinned version to the target:
   `gh api "repos/HolyArrs/HolyArrs/contents/CHANGELOG.md" --jq '.content' | base64 -d`
2. Run `./agent media-check` against a stack with the new version.
3. Fix any [FAIL] lines before committing the version bump.
4. Update `holyarrs: image: holyarrs/holyarrs:<new-version>` in `compose.yaml`.
5. Update `"min_app_version"` in `plugin/holyarrs-plugin.json` if the plugin
   uses any feature added in the new version.
6. Commit as: `Re-baseline on HolyArrs <version>: <one-line reason>`

## Drift detection

```sh
# Check if the running HolyArrs version has moved ahead of the pin:
./agent media-check
# The version check step (added in Epic 2) warns when the running version
# is more than a minor version ahead of the pin.
```
```

### 6.2 `compose.yaml` — add version pin comment

On the `holyarrs` image line, add a comment:

```yaml
    image: holyarrs/holyarrs:1.3.13   # see docs/upgrade.md before bumping
```

---

## Commit sequence

Work in this order; each commit should leave the branch in a runnable state.

```
1. docs/upgrade.md, compose.yaml comment        (Epic 6 — no code risk)
2. .env.example, media_setup.py AGENT_SCOPES    (Epic 2a — config only)
3. media_check.py scope verification            (Epic 2b — check only)
4. docs/install.md scope table                  (Epic 2c — docs only)
5. plugin/: go.mod, main.go, client.go          (Epic 1a — plugin skeleton)
6. plugin/: hooks.go (after discovery)          (Epic 1b — event loop)
7. plugin/: widget.go (after discovery)         (Epic 1c — widget)
8. Dockerfile plugin-build stage                (Epic 1d — build)
9. compose.yaml plugin-install service          (Epic 1e — compose)
10. seed-media-tasks.sh watcher prompt           (Epic 3)
11. media.ts holyarrs_decision tool             (Epic 5a — after discovery)
12. holyarrs skill text update                  (Epic 5b)
13. plugin/hooks.go update decision message     (Epic 5c)
```

---

## Unknowns — resolve before coding the affected epic

| Unknown | How to resolve |
|---|---|
| `alerts.events.subscribe` response envelope shape (`{"id":..., "data":...}` assumed) | Read HolyArrs source: hook handler for `/api/v1/plugin-hooks/alerts.events.subscribe` |
| `alerts.events.subscribe` event type strings (`"library.added"` etc. assumed) | Same source file; list all emitted event types |
| `pages.home-widget` response body shape | Read HolyArrs source: hook handler for `/api/v1/plugin-hooks/pages.home-widget` |
| `GET /api/v1/keys/current` scope endpoint | Search HolyArrs source for key introspection routes; skip the check if absent |
| `POST /api/v1/downloads/<id>/decision` path and body | Search HolyArrs source for decisions handler |
| Plugin hook poll timeout (90s assumed) | Read HolyArrs source: how long does it hold the connection before 204? |

For each unknown, run the relevant `gh api` command to fetch the source, read
it, write the confirmed shape as a Go struct or Python dict comment in the
relevant file, and remove the `// DISCOVER` annotation.

---

## Definition of done

```sh
# All of these must pass before the branch is ready for review:

# 1. Plugin manifest validates:
python3 /tmp/check.py --src plugin/holyarrs-plugin.json

# 2. Plugin builds for all three arches:
cd plugin
CGO_ENABLED=0 GOOS=linux GOARCH=amd64 go build .
CGO_ENABLED=0 GOOS=linux GOARCH=arm64 go build .
CGO_ENABLED=0 GOOS=linux GOARCH=arm GOARM=7 go build .
go test ./...

# 3. Full stack check passes:
./agent up && ./agent media-check
# Expected: all lines PASS, including new scope and version checks.

# 4. No DISCOVER annotations remain in any file:
grep -r "DISCOVER" plugin/ pi/ scripts/ && echo "FAIL: unresolved discoveries" || echo "PASS"

# 5. Git log is clean — each commit builds and passes media-check:
git log --oneline feature/holyarrs-plugin-bridge ^main
```
