# media-agent

A single-owner **media agent**: a fork of the workspace-agent stack (below),
purpose-built to operate a HolyArrs media service and a Jellyfin library in
natural language. One Docker Compose project runs the agent **and** the
backends it fronts — HolyArrs, Jellyfin, qBittorrent, SABnzbd — over one
shared `/data/media` tree. The agent acts on HolyArrs strictly as an end
user (its native MCP endpoint plus user-scope REST), plays titles and
trailers through Jellyfin's session API, curates a Fresh Trailers shelf
nightly against a learned taste profile, and notifies the owner when an
asked-for title lands. There is no operations GUI: conversation is the
interface, Jellyfin is the only screen. Front ends (the Mac voice client, a
chat UI, Discord) are separate clients of the agent API (`POST /v1/chat`,
`/v1/notifications`) and are not part of this repository.

## Intention

The *arr stack made media servers powerful and miserable in equal measure:
five services, five logins, and a wall of admin screens between wanting a
movie and watching it. HolyArrs collapses the services into one. This agent
collapses the *operation* into conversation.

The intention is an appliance with exactly two surfaces:

- **Conversation is the control surface.** Asking for a title, checking a
  download, playing a trailer on the TV, being told when something lands —
  all of it happens by talking to the agent, through whatever front end is
  attached to its API (terminal today; voice, chat apps and Discord are
  thin clients of the same endpoint).
- **Jellyfin is the only screen.** Browsing and watching happen there,
  including the agent's own output: every night it stocks a **Fresh
  Trailers** shelf in Jellyfin with trailers for new releases it thinks
  you'll want, scored against what you've actually watched, finished,
  favorited and rejected.

The agent is deliberately *not* an administrator. It connects to HolyArrs
as an ordinary end user — its native MCP endpoint and a user-scoped API
key — so it can search, look things up, watch downloads, check health and
place requests, and nothing more. Setup that touches sources, download
clients, folders or rules is done once, by a human, in the HolyArrs UI.
Everything it does is visible in HolyArrs' History as "By AI". If a
backend is down, the agent says so and promises nothing.

Confirmation is delegated, not tedious: when *you* name a title, your
request is the confirmation and the agent places the ask itself, reporting
what it did; when the *agent* suggests something, it shows you the summary
and waits. The exact boundary lives in a plain-language confirmation
policy you can re-tune any time just by telling the agent ("always confirm
series", "confirm anything over 40 GB") — it remembers. And instructions
with a future in them — "play the first episode when it's downloaded" —
are recorded as durable goals with deadlines, then worked by a 15-minute
watcher that health-checks the backends each tick, plays the episode when
it lands and a TV is reachable, and expires with one honest explanation
instead of dying silently.

## What using it looks like

> **You:** What's downloading?
> **Agent:** Two things. *The Brutalist* is at 62% via qBittorrent, about
> 25 minutes out. *Severance* S02E04 finished and is importing now.

> **You:** Do we have anything by Park Chan-wook?
> **Agent:** In the library: *Oldboy* and *The Handmaiden*. I can also ask
> for *Decision to Leave* — want me to?

> **You:** Play the trailer for the third one from last night's batch.
> **Agent:** *(resolves "third one" through the trailer manifest)* Playing
> the *Mickey 17* trailer on Living Room.

> **You:** Queue that one.
> **Agent:** Here's what HolyArrs will ask for: *Mickey 17* (2025), movie.
> Confirm and I'll place the ask. *(you confirm; the ask is placed)*
> …later, unprompted, via the notification inbox: *Mickey 17* is in the
> library. Want it on the TV?

And once something is in the library, the agent is the remote:

> **You:** Put Severance on the TV.
> **Agent:** Playing *Severance* S02E05 — the next episode you haven't
> seen — on Living Room.
> **You:** Pause it. … Okay, back 30 seconds and keep going.
> **Agent:** *(checks the session's position, seeks back 30s, resumes)*
> Done — resumed at 12:04.
> **You:** Queue up the rest of the season after this one.
> **Agent:** Queued S02E06–E09 after the current episode.

And while you sleep, the 02:30 run gathers new releases, drops anything
you already have or have rejected, ranks the rest against your taste
profile (with three deliberate wildcards), fetches the trailers, and
prunes anything stale — so the Fresh Trailers shelf is simply *there*
when you next open Jellyfin.

## Instantiate

Prerequisites: a Docker host with ~16 GB RAM, a tool-capable LLM endpoint,
and about 20 minutes. Steps in order — `./agent media-check` at the end
verifies every one of them, including that the backends are actually up:

1. `cp .env.example .env` and fill in section 1 (model backend). Create the
   media tree: `mkdir -p media-data/{movies,tv,music,downloads,trailers}`.
2. `./agent init` (generates internal tokens) and `./agent up`.
3. **HolyArrs one-time setup** (web UI, by hand — the agent never does
   admin): add the `/data/media/...` library folders; add your Sources and
   the two download clients (they are already running in the stack); set
   Pick rules; link Jellyfin (Settings > Media servers) so imports refresh
   Jellyfin automatically; create the **Fresh Trailers** library's
   counterpart in Jellyfin (step 4) — then in Settings > AI apps switch on
   "Let AI apps connect" and make an **AI key**, and in Settings > API make
   a **read+write API key**.
4. **Jellyfin one-time setup**: create the libraries over the same folders,
   including **Fresh Trailers** (home-videos type, folder
   `/data/media/trailers`); make an API key (Dashboard > API Keys) and note
   the owner's user ID.
5. Put the four keys/IDs and a TMDB read token into `.env` (sections 2–3),
   then `./agent up` again to pick them up.
6. `./agent media-check` — all checks must pass, including the MCP
   handshake and the exact MCP tool set this agent expects.
7. `./agent media-seed` — creates the nightly curation task (02:30) and the
   ask-completion watcher (every 15 min).
8. `./agent chat` and try: "What's downloading?", "Do we have <a title>?",
   "Play the trailer for <a title> on the TV."

What the fork changed versus upstream, and why, is recorded in
`docs/architecture.md` under "Media fork adaptations". The upstream README
follows.

---

# agent (upstream)

A persistent, single-owner workspace agent extracted from
[pi-os-admin](https://github.com/MayankTahil/pi-os-admin). Original Pi handles
reasoning and tools. Docker Compose runs its memory, knowledge and dreaming
services, plus lightweight recurring tasks. Bring a tool-capable LLM endpoint; add specialist credentials as needed.

## Separate Mac client

The local app is maintained in private [MayankTahil/agent-voice](https://github.com/MayankTahil/agent-voice).
This repository owns the backend API, reasoning, tools, memory and specialist
integrations. The client repository owns Swift UI, Wispr input, chat/Inbox,
speech playback, packaging and host support. Both use main. The older
agent-os-voice and pi-os-voice repositories remain archived predecessors.
See [fresh installation](docs/install.md) and [the split record](docs/repository-consolidation.md).

## Start

For a new backend and Mac client, follow the [fresh installation guide](docs/install.md).

Requires Docker with Compose v2 and Python 3 on the host. No host Node installation,
systemd, GPU, Brev account or checkout of another private repository is required.
Allow roughly 6–8 GiB of RAM for the full stack and space for its images and data;
this is a starting allocation, not a measured capacity guarantee.

```sh
git clone git@github.com:MayankTahil/agent.git
cd agent
./agent init
# Edit .env: set LLM_BASE_URL, LLM_MODEL, and LLM_API_KEY if required.
./agent up
./agent chat
```

For a model on your host, use `http://host.docker.internal:8000/v1`. For a remote
provider, use its complete Chat Completions base URL, including `/v1` where required.
The model must support tool calls. Graphiti also needs structured JSON output.
Choose context/output limits supported by the actual endpoint. Endpoint reachability
alone does not establish tool or graph-extraction compatibility.

`./agent init` creates a private `.env`, generates internal tokens and preserves
existing values. Provider keys are never baked into images. `docker compose up -d
--build --wait` also works after initialization. The full stack includes:

| Service | Responsibility |
| --- | --- |
| `agent` | Pi terminal, persistent sessions, authenticated HTTP API, specialist CLIs |
| `memory` | Python/SQLite journal and retry queue, native Letta/MemFS, Graphiti projections |
| `neo4j` | Derived temporal experience graph |
| `knowledge` | OpenKnowledge MCP corpus with local version history and lexical search |
| `dreamer` | Lightweight cron tasks and separate Pi instances for reflection |
| `workbench` (optional profile) | Read-only diagnostic views and a chat relay for the Zellij workspace |

The default setup runs on CPU and calls your backend for inference. The pinned
MiniLM embedding model downloads on first graph use and stays in the memory volume.
`GRAPH_ENABLED=false` or `LETTA_ENABLED=false` disables the corresponding memory
projection; the journal remains usable. The graph container stays present in the
standard Compose topology even when graph projection is disabled.

## Use the agent

The [first-person identity](pi/IDENTITY.md) is seeded into persistent state once
and retained across image updates. Tool instructions and learned preferences stay
separate. See [identity setup and deliberate changes](docs/identity.md).

For a terminal cockpit with conversation, live tool evidence, memory, scheduled
work and an agent container shell, install Zellij on the host and run `./agent desk` after
configuring `.env`. It starts missing/stopped services, preserves healthy containers,
and restores missing or exited workspace panes. Routine attachment does not rebuild
existing services. `./agent desk --stop` stops only its optional sidecar; the core
agent remains independent. On macOS, `./agent desk profile --install --name "Agent Workspace"`
creates an iTerm profile for this checkout. Other terminals and SSH sessions use
the same host-side launcher. `./agent interrogation` selects a running stack;
`./agent desk --attach-only` starts only its optional sidecar and requires a ready
core. Zsh name completion is available through `terminal/interrogation.zsh`.
See [the workbench guide](docs/workbench.md) for setup, reconnects, controls,
trace limits, and the first specialist-continuity interrogation.

```sh
./agent ask "Inspect the files in /workspace and propose a plan."
./agent chat --session-id project-a
./agent status
./agent logs agent
```

For a consultant or developer reviewing the same installation, `./agent observe`
lists recent sessions. `./agent observe --session-id project-a` reads saved messages;
`./agent observe --run-id latest` shows tool completion/error flags and usage for
the latest API/ask run. These are read-only and work during a chat. Interactive
terminal turns have saved sessions but do not create separate API run traces.
See [the field-testing workflow](docs/field-testing.md).

The [fresh deployment capability report](docs/capability-baseline.md) records real
Qwen, Codex, Claude and Perplexity checks, including the original failures.
The [memory reliability contract](docs/memory-reliability.md) now enforces bound
project scope, fresh journal evidence, correction lineage and explicit degradation.
Bounded Letta-backed synthesis and graph relationship fixtures are qualified;
semantic completeness and arbitrary artifact verification remain limited.
The [capability and skill guide](docs/capabilities.md) describes discovery, exact
payload approval, credential isolation, reviewed installation and rollback.
The [seven-sprint development roadmap](docs/development-roadmap.md) preserves the
planned reliability and controlled-improvement work, with acceptance gates and
the next implementation unit. Its milestone records distinguish qualified work
from the remaining plan.

Put files in `./work`, mounted at `/workspace`, or set `WORK_DIR` to a dedicated
project directory. The default terminal and API use the `default` session; a named
session has its own conversation. A file lock prevents terminal/API turns from
writing concurrently. This is one owner/environment, with no Surface ACL broker.

The API listens only on `127.0.0.1:8787` by default:

```http
POST /v1/chat
Authorization: Bearer <AGENT_API_TOKEN from your private .env>
Content-Type: application/json

{"message":"Summarize this project.","session_id":"project-a"}
```

It returns `answer`, `session_id` and `run_id` after the turn completes. `409`
means another terminal/API turn holds the lock. `502` means execution did not
complete successfully. `GET /healthz` is a process check, not a live inference
test. This small API is blocking JSON, not an OpenAI-compatible inference proxy.

An optional `response_instructions` string (up to 4,000 characters) supplies
conversational preferences for that turn. It is appended to Pi's normal system
context while `message` remains unchanged. Omit it or send an empty string to use
the normal context alone. Compatible backends advertise `response_instructions`
in the `capabilities` array returned by `/healthz`.

## Mac app with spoken replies

Run `./agent voice --client-repo /path/to/agent-voice` on an Apple Silicon Mac to build and open **Agent Voice**,
adapted from the OS Voice frontend. Text chat replies remain silent; voice-mode replies play locally through
Qwen3-TTS or the Mac system voice, using the same persistent backend session. It reuses installed OS Voice models when available, stores its client
token in Keychain, and keeps a separate app/history. [Setup and behavior](docs/voice.md).

## Optional specialists

Set `CLAUDE_API_KEY`, `CODEX_API_KEY`, and/or `PERPLEXITY_API_KEY` in `.env`.
Blank keys disable configured-key routes; explicitly selected native logins remain separate. Claude and Codex use their pinned CLI default model
unless overridden; Perplexity defaults to `sonar`.

For a managed gateway, set each `*_BASE_URL` and exact `*_MODEL` alias. Claude
needs a Messages-compatible root; Codex needs a Responses-compatible base including
`/v1`; Perplexity accepts Chat Completions or `PERPLEXITY_API=responses`. The primary
LLM can be entirely independent of these services. API-key/gateway routes and explicitly selected native account connections are
supported; see [private provider connections](docs/provider-connections.md).

Ask the agent to use its `specialists` skill, or call `pi-delegate` inside the
container. Coding delegates default to read-only. `--allow-edits` explicitly enables
their scoped editing mode. Results need independent review. A provider without
configured credentials is never silently used as a fallback.

## Dreaming and personalization

Dreaming is enabled by default at **03:00 UTC daily**. It uses your backend and can
incur inference charges. Its settings are persisted independently after first boot.
Speak to the agent:

- “Dream now and show me what you learned.”
- “Run a dry run first.”
- “Dream at 2:30 each night in America/Los_Angeles.”
- “Keep at least 100 memories; archive unpinned memories older than 120 days.”
- “Pause scheduled dreaming but keep manual runs available.”
- “Show my learned preferences and disable the one about concise answers.”
- “Undo the pruning from the last run.”

The `dreaming_control` tool and bundled skill configure every scheduler setting.
Each run launches another original-Pi instance with a bounded historical evidence
bundle. That child proposes experiences and explicit preferences; the service
validates citations and applies allowed changes. It does not modify model weights.
Experiences are marked hypotheses. Personalization uses literal explicit human
statements, with current instructions taking precedence. Pruning archives records;
Undo restores and pins them. [Details and all controls](docs/dreaming.md).

```sh
./agent dream '{"action":"run","dry_run":true}'
./agent dream '{"action":"status"}'
./agent dream '{"action":"configure","settings":{"enabled":false}}'
```

## Schedule recurring work

The bundled `scheduling` skill lets the agent create, edit, pause, resume, delete
and run named cron tasks. For example: “Every weekday at 9am in Los Angeles,
review /workspace/project and save a status report.” Each run starts a fresh Pi
session with the normal tools, memory and learned preferences. Ask for recent
results or inspect them through the terminal:

```sh
./agent schedule
./agent schedule '{"action":"create","task":{"name":"Daily review","prompt":"Review /workspace and save a concise status report to /workspace/status.md.","schedule":"0 9 * * 1-5","timezone":"America/Los_Angeles"}}'
./agent schedule '{"action":"history"}'
```

This reuses `dreamer` and Python's standard library: no extra container, database,
queue service or scheduling dependency. Tasks persist across restarts; one task
runs at a time and shares the interactive agent's turn lock. Results are saved;
there is no default push notification. No general tasks are created automatically.
See [scheduling controls and execution rules](docs/scheduling.md).

For work spanning sessions, [durable goals](docs/goals.md) retain checkpoints and
bind scheduled steps to a memory project. Inspect with `./agent goals`; execution,
host-reviewed completion and local inbox acknowledgement are separate receipts.

## State and operations

Named volumes retain sessions, journal, projections, corpus, schedules and dreaming state.
`./agent down` retains volumes. **`docker compose down -v` deletes them.** Stop all
services before taking a consistent backup of volumes and the work directory;
store `.env` separately as a secret. Never commit either backup to Git.

See [saving the baseline and redeploying](docs/redeployment.md) for the complete
source/configuration/state split, container recreation, and a fresh sandbox that
does not inherit old conversations or test memories.

The API is loopback-only and authenticated; memory, graph, knowledge and dreaming
ports are not published. OpenKnowledge trusts the private Compose network. The
agent has the mounted workspace and its runtime credentials; no Docker socket,
host root, privileged mode or Surface isolation shim is included. Containers and
role prompts are not an adversarial multi-user sandbox.

Use `HERDSMAN_ENABLED=true` to load the retained Herdsman package when you want
its additional Pi delegation tools. It is off by default. Compose and `exec`
replace Herdr/systemd process management for this distribution.

## Development and provenance

```sh
npm ci --ignore-scripts
./agent check
```

See the [maintainer map](docs/maintenance.md) for debugging and refactoring across
milestones, including code ownership, focused checks and qualification limits.
See [architecture](docs/architecture.md), [context extraction](docs/project-context.md),
[validation](docs/validation.md), and [third-party notices](THIRD_PARTY.md).
`upstream.json` records original file hashes and the exact source revision.
Npm locks and `requirements-graph.lock` pin dependencies. The source integration
has no selected open-source license; this repository remains private.

Use the [independent evaluation suite](docs/evaluation.md) to grade artifacts and
current memory state. The [development journal](docs/development-journal.md) tracks
tests, discoveries and commit-pinned evidence across milestones.
