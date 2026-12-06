# Architecture

## Media fork adaptations (this repository)

Built (from 2026-10-19) as a single-purpose media agent fronting
HolyArrs + Jellyfin. Adaptations, each deliberate:

- **One Compose project** now includes `holyarrs` (pinned 1.3.13,
  re-baselined from 1.1.4 on 2026-11-30; `HOLYARRS_FLAGS=ai_apps`,
  own-keys metadata mode), `jellyfin` (10.10),
  `qbittorrent` and `nzbget`, all mounting one host media tree at
  `/data/media` so paths are identical in every container.
- **Removed from the deployment**: Neo4j/Graphiti (`GRAPH_ENABLED=false`,
  service deleted — the media world model is a taste profile, a manifest and
  a never-again list, not a temporal graph), the OpenKnowledge corpus service
  and its skill, all specialist delegates and their extensions/skills
  (nothing in the media job delegates coding/research), and the workbench
  service. The journal + Letta memory, dreamer scheduler, reviewed skill
  lifecycle and `notify_owner` are preserved unchanged.
- **`configure.py`**: the generated `mcp.json` is now built from deployment
  inputs — a `holyarrs` server (URL + optional Bearer AI key via
  `HOLYARRS_MCP_URL`/`HOLYARRS_MCP_KEY`, all seven tools direct) and the
  knowledge server only when `KNOWLEDGE_URL` is set.
- **New extension `pi/extensions/media.ts`**: deterministic tools over the
  HolyArrs REST API (Explore, asks) and Jellyfin API (sessions with live
  play state, item search, play/queue via PlayNow/PlayNext/PlayLast,
  transport control — pause/resume/stop/next/previous/seek/volume — Next Up,
  episode lists, resume list, user data, refresh), plus a cached
  `backend_status` probe the system prompt requires before media actions.
- **New skills**: `holyarrs` (operating the service expertly as an end
  user: ask confirm-token protocol, limits, error taxonomy, troubleshooting
  playbooks), `jellyfin` (Jellyfin as a conversational remote: session
  choice, Next-Up-first series handling, resume, queueing runs, transport
  mapping, and the honest edges — no details-page navigation, no URL
  playback, fire-and-forget commands), `media-curator` (nightly trailer
  curation against the taste profile), `media-concierge` (conversation
  playbook: manifest resolution, playback, completion notices,
  degraded-backend behaviour).
- **Delegated confirmation + play-when-ready**: the HolyArrs confirm token
  is spent by the agent; whether the owner sees a summary first is policy,
  held in `/workspace/media/confirmation-policy.md` (default template ships
  with the media-concierge skill; explicit owner requests self-confirm,
  agent suggestions never do, and owner-stated rules update the file).
  Future-tense instructions ("play E01 when it lands") are recorded as a
  durable goal plus an entry in `/workspace/media/pending-playback.json`,
  and the seeded 15-minute watcher fulfils or expires them — fresh Pi
  session per tick with a `backend_status` health check, rather than a
  long-lived polling subagent.
- **Instantiation**: `.env.example` is the prerequisite contract;
  `scripts/media_check.py` (`./agent media-check`) verifies inputs, the
  media tree, both backends, the MCP handshake and tool set, and the agent
  API. `scripts/seed-media-tasks.sh` (`./agent media-seed`) creates the
  curation and watcher schedules. `scripts/media_setup.py`
  (`./agent setup`, added 2026-11-16) is the guided alternative to the
  manual UI steps: an interview that injects each answer into the owning
  service (HolyArrs setup/folders/downloaders/sources/media-servers/key
  endpoints, NZBGet JSON-RPC, Jellyfin Startup API), mints the agent's
  scoped keys itself, and writes `.env`. Credentials are collected with
  getpass on the host only — never through the LLM — and the HolyArrs
  owner password is used for one transient session and discarded.
  Pick rules are deliberately left to the UI (free-form rule body).
  DRAFT — UNVALIDATED: written against the HolyArrs 1.1.4 OpenAPI
  schemas, re-diffed against the 1.3.x OpenAPI and source on
  2026-11-30 (no wizard field removed or newly required; folder and
  downloader `kind` strings proven from source — folder kind is
  `show`, not `tv`). First live run is expected to fix the remaining
  soft spots (key-response shapes, NZBGet `saveconfig`).
- **Dockerfile**: adds `ffmpeg`, `jq`, and pinned `yt-dlp` for trailer
  materialization.
- **HolyArrs bridge plugin** (`plugin/`, branch
  `feature/holyarrs-plugin-bridge`, 2026-11-30): a stdlib-only Go plugin
  for HolyArrs' plugin system. It subscribes to HolyArrs events via the
  stdin JSON-line feed (`access.events`: library.import, download.done,
  download.failed, download.rejected, request.available,
  library.needs_decision, system.disk_low), dedupes by history id, and
  forwards them to the agent API with per-event prompts; it also declares
  the Fresh Trailers home widget (PUT Card) from the trailer manifest in
  the owner-approved workspace folder. Staged by the `plugin-install`
  Compose profile into HolyArrs' developer folder
  (`/config/plugins/_dev/holyarr-agent/`). The plugin is an accelerator:
  the 15-minute watcher (renamed "Play-when-ready watcher") remains the
  safety net and owns completion notifications via a `notified_at` stamp
  so the two paths never double-ping. Discovery note: API key scopes are
  HolyArrs' coarse set (`read,write` for the agent); the fine-grained
  names are plugin permissions only. `media_check.py` guards both the
  scope set and version drift against the compose pin
  (`docs/upgrade.md`). Also fixed: `package.json` never registered
  `pi/extensions/media.ts`, so its tools were not loaded.
- **MCP surfaces: `trailers` and `needs_decision`/`decide`** (proposed
  and built by this project; merged upstream into HolyArrs 1.3.28 —
  HolyArrs/HolyArrs #1521, #1522 — so they are stock from 1.3.28 on;
  older stock lacks them, with no behavior change there): the agent
  prefers these MCP surfaces when present and falls back to today's paths
  when absent. Upstream's merged version refines the decide surface:
  an import with replace also waits for the person's approval (like
  `stop`), and straight choices count toward the key's 5-actions/hour
  cap. Widget rows linking to owner-approved websites (for the Fresh
  Trailers hand-off to Jellyfin) likewise merged upstream (#1523),
  with serve-time re-checking and full i18n for the outside-link label. Detection is one shared stdlib helper
  (`scripts/holyarrs_mcp.py`): JSON-RPC `initialize` + `tools/list` over
  `/api/v1/mcp` with the AI key, presence by tool name, cached per
  process; a failed probe means "absent", never an error to the owner.
  `fetch_trailer.py` gains a `--batch` mode (single-title mode unchanged):
  one batched `trailers` call per 40 `{kind, tmdb_id}` titles, signed
  `mp4_url` downloads into the Fresh Trailers library with today's naming
  and manifest mapping (trailer → TMDB id); a title without `mp4_url`, a
  per-item error, or a failed download takes the yt-dlp path for that
  title only, and a stock build takes yt-dlp for the whole batch.
  `holyarrs_needs_decision`/`holyarrs_decide` (REST) stay as the fallback;
  on the MCP surface `search`/`turn_down`/`import` execute immediately
  (key needs the `control` MCP group) under the same
  one-re-search-per-title-per-incident rule, and `stop` is a two-call
  confirm (summary + slot/action-bound `confirm_token`, owner OK between
  calls) — matching the existing confirmation policy, which is otherwise
  unchanged. The setup wizard now mints the MCP key with
  `mcp_groups: ["see", "add", "control"]` (control is what lets the agent
  run searches/imports via MCP `decide`; the owner can narrow the key in
  HolyArrs afterwards), falling back to `["see", "add"]` then no groups
  when the server rejects, in the existing degrade style. `media_check.py`
  reports the three surfaces' availability as informational present/absent
  lines after the existing tools/list assertion; absence never fails.
- **Not yet live-validated**: this fork has been syntax- and
  structure-checked only; the full instantiation path (README steps 1–8)
  awaits a run on the target host with real backends and keys. The
  fork-MCP surfaces above are additionally untestable against stock
  1.3.13 by construction — they are exercised only where the fork build
  is installed.

This is a single-owner agent stack built directly on the Pi CLI, not a new
agent framework layered over an existing one.
The Pi CLI is invoked directly for terminal and HTTP turns. No Surface controller,
scoped Unix broker, worker ACL shim, Kubernetes app plane or guest invitation
service is carried over. See [ADR 0001](decisions/0001-single-agent-compose.md).

The [4.1 investigation plan](milestone-4-1.md) reviews these boundaries before
hardening progress, capacity and context cost. It proposes changes; implemented
ownership remains as described below. Use the [maintainer checkpoints](maintenance.md#architecture-checkpoints)
to reassess the whole design at milestone boundaries and before shared-contract changes.

```mermaid
flowchart TD
  Owner[Terminal or HTTP client] --> Pi[Original Pi]
  Pi --> LLM[Configured LLM endpoint]
  Pi --> Specialists[Claude Code / Codex / Perplexity]
  Pi --> Memory[Python memory API]
  Memory --> Journal[SQLite journal + transactional outbox]
  Journal --> Worker[Serial projection worker]
  Worker --> Letta[Letta App Server + MemFS]
  Worker --> Graphiti[Graphiti]
  Graphiti --> Neo4j[Neo4j]
  Graphiti --> Embed[CPU MiniLM embeddings]
  Letta --> LLM
  Graphiti --> LLM
  Pi --> Knowledge[OpenKnowledge MCP + separate corpus]
  Pi --> Tasks[Scheduling control API + durable task queue]
  Tasks --> Pi
  Pi --> Dreamer[Dreaming control API]
  Cron[Persisted cron schedule] --> Dreamer
  Sessions[Saved Pi conversations] --> Dreamer
  Journal --> Dreamer
  Dreamer --> Child[Separate Pi reflection instance]
  Child --> LLM
  Child --> Proposals[Evidence-linked proposals]
  Proposals --> Memory
  Proposals --> Profile[Literal user preferences]
  Profile --> Pi
```

## Preserved components

| Component | Pin | Use |
| --- | --- | --- |
| Pi / pi-ai | 1.1.0 | Agent harness and tool schema |
| Node | 22.23.3 | Pi, Letta and specialist CLIs |
| Python | Debian Bookworm Python 3.11 | API, journal, orchestration, scheduler |
| Letta Code | 0.34.10 | Local App Server and native MemFS |
| Graphiti | 0.30.2 | Derived temporal graph |
| Neo4j Community | 5.26.12 + source digest | Graph persistence |
| Sentence Transformers | 5.1.2 | CPU embeddings |
| MiniLM | all-MiniLM-L6-v2, revision 1110a243fdf4706b3f48f1d95db1a4f5529b4d41 | 384-dimension embeddings |
| OpenKnowledge | 0.85.0 on Node 24.21.0 | Lexical reference corpus and MCP |
| Claude Code | 2.1.296 | Optional specialist |
| Codex | 0.162.1 | Optional specialist |
| Herdsman | 0.23.0 | Optional Pi delegation package |

## Memory remains authoritative at the journal

Record and enabled projection jobs commit in one SQLite transaction. Stable retry
keys prevent duplicate recording. Corrections and forgetting increment generations
and queue derived-index removal. Stale jobs cannot replace a later generation.
The serial worker retains bounded retries and failure receipts. Letta writes use
the original authenticated native transport and verify file content plus committed
MemFS history. A model acknowledgement alone is not a verified write.

Graph recall only includes relationships whose source experience IDs are still
active. Relationships are a derived view and can be incomplete. Graph extraction
has source consistency checks; these do not prove semantic completeness. Letta
synthesis is opt-in during recall because it consumes another model turn.

The memory container keeps Letta and its projection verifier together: the native
verifier requires loopback transport and access to that same MemFS checkout.
Compose manages the container. Letta setup failure or child exit leaves journal
HTTP available with explicit degraded service health; the operator can restart
memory after addressing the cause. The projection worker retains failure receipts.
Neo4j remains a separate service.

The [memory reliability contract](memory-reliability.md) adds transactional project
revisions, session-bound scope, current-turn recall receipts and bounded read-only
repair. Finalized memory answers require a current journal revision; structured
answers and known historical citations are checked against recalled records.
This cooperative guard does not establish a security ACL or verify arbitrary prose.

## Runtime changes

- `config.py`, `store.py`, `adapters.py`, `graph.py`, `model_settings.py`, and
  `telemetry.py` retain the core source implementation, with a retention-floor
  addition and revisioned snapshot/correction checks in `store.py`.
- `memory.py` removes workspace/coding proxy routes, accepts a container bind
  address, and exposes bounded catalog, archive, restore, Undo and prune-candidate
  operations through the same authenticated memory interface.
- `delegates.py` retains source parsing and process controls; independent provider
  endpoints replace the one shared NVIDIA router. The original workstation installer
  and key-management CLI are replaced by `.env` initialization.
- `agent_runtime/` supplies private configuration, turn locking, the small HTTP
  API, service supervision and the new single-agent dreaming and general task scheduler.
- Pi extensions connect to memory over the private network and load a bounded
  preference block before each turn. Knowledge uses Pi's native MCP client.
- `scripts/observe.py` reads saved session text and run tool summaries for owner-led
  evaluation without acquiring the turn lock or invoking a model. It excludes tool
  arguments/results and thinking, bounds transcript reads, and redacts known active
  credentials. It does not mutate state or continuously monitor conversations.
- The runtime CLI accepts session options between `ask` and its message. Baseline
  field testing also informed explicit assertion and memory-correction guidance:
  a retry key cannot be reused with different content, and failed corrections must
  not be described as successful. These prompts do not guarantee model compliance.
- Reflection regenerates malformed JSON once, within its original time budget,
  and records both attempts. Evidence validation still precedes all memory,
  personalization and pruning changes; unrepaired output fails without applying.
- `agent_workbench/` is an optional Compose profile with a standard-library
  diagnostic API and fixed chat relay. The host's Zellij/curses workspace reads
  redacted snapshots through this service. Core services have no dependency on it;
  it does not change model calls or prompts. See [workbench](workbench.md).
- The portable `terminal/Agent Workspace.command` locates its checkout at launch;
  `./agent desk profile` generates a checkout-specific iTerm profile, optionally
  installed with `--install` on macOS. The terminal runs on the Docker host, locally
  or over SSH. Develop uses host Docker execution directly; diagnostic/chat panes
  use the optional sidecar. Profiles contain paths, never runtime credentials.
- Workspace startup checks engine/configuration, skips startup when services are
  ready, and recovers missing/stopped services with Compose `--no-recreate` and
  bounded health waiting. It restores missing standard views and exited managed
  panes without replacing live shells or replaying agent requests. Explicit source
  updates remain separate from ordinary attachment.
- Interrogation discovery reads running Compose labels and selects the installation's
  original project/configuration. Strict sidecar attachment (`desk --attach-only`)
  requires a ready core, skips initialization and starts only workbench with
  `--no-deps --no-recreate`. `--prepare` performs this without opening terminal panes.
  The optional zsh command offers a running-stack picker and name completion.
- The first-person identity is seeded from `pi/IDENTITY.md` into
  `/data/identity.md` once. Initialization preserves that owner copy and combines
  it with the image's `pi/APPEND_SYSTEM.md` operating instructions in a primary
  `/data/pi/SYSTEM.md`, selected explicitly for each Pi invocation. Reflection
  children retain their narrow instructions. See [identity](identity.md).

The terminal and HTTP API serialize ordinary turns. Dreaming deliberately has a
different state volume, session, process and turn lock; it can run alongside an
ordinary turn. Both consume the configured backend's capacity. Schedule background
work appropriately for a single-slot backend. No model replicas are provisioned.

## State

| Volume | Contents |
| --- | --- |
| agent-state | Persistent identity, Pi config/sessions, private turn and delegate traces |
| memory-state | Journal, outbox, Letta MemFS/backend, embedding cache |
| dream-state | Scheduler config/task queue, checkpoints, proposals, receipts, preferences, child sessions |
| knowledge-data / knowledge-home | Corpus, local Git history and OpenKnowledge metadata |
| graph-data | Neo4j graph |

The dreamer receives a read-only mount of agent state. The optional workbench
receives read-only agent, memory, dream and workspace mounts. The main agent gets
preferences through its authenticated dreaming control endpoint. The reflection
child receives a bounded JSON bundle and has tools, extensions, skills and MCP
disabled. This limits side effects; it is not a separate adversarial tenant.

## General scheduled tasks

The [durable goal contract](goals.md) extends this scheduler's atomic state with
revisioned checkpoints, stable dispatch keys, explicit memory scope, retained
uncertain outcomes and a local inbox. Goal-linked steps start fresh Pi sessions
with current checkpoint context. Host attestation of independently checked work
and digest-bound inbox acknowledgement are separate operator operations; neither
is granted by a model completion claim. The operator credential stays in dreamer.
This remains one service and one state transaction, with bounded retained evidence.

The same `dreamer` process hosts a small standard-library task loop and authenticated
`/v1/tasks` endpoint. A private atomic JSON file stores up to 50 task definitions,
32 pending runs and the latest 200 completed receipts. The queue submits one normal
agent API request at a time using a fresh `scheduled-…` session. Normal turn locking
also serializes these runs against terminal/API work. Dreaming keeps its independent
child and lock; scheduling does not add another service or runtime package.

The task slot and queued brief are saved together before dispatch. A running marker
is saved before the HTTP call. Only a proven lock conflict is retried; uncertain
requests and interrupted running markers require inspection rather than automatic
replay. Scheduled briefs are tagged as automated evidence when dreaming reads Pi
sessions, so they cannot supply human preference citations. See [execution
semantics](scheduling.md).

## Diagnostic baseline integration

The `interact` host helper sends one authenticated operator-labeled turn, optionally
selects it in the workbench, and retains a private receipt without automatic retry.
Its label is not a server-enforced message origin. Knowledge schemas are deferred
except search/exec; the agent discovers other approved tools when needed. Journal
recall defaults to no derived graph traversal. The typed `specialist_control`
extension exposes configured gateway delegation and durable failure receipts.
Codex has a local sandbox preflight and an optional namespace-compatible Compose
overlay; see [specialists](specialists.md). These changes do not add native
specialist session continuation or automatic source-code self-deployment.

The Docker-host `backend` helper manages same-gateway conversation model changes.
It validates an agent-only configuration delta, holds the ordinary and specialist
locks while recreating agent, and preserves state and the CLI selection. Private
profiles, backups and receipts remain host-owned; no new model-management endpoint
or runtime privilege is introduced. See [model backends](model-backends.md).

### Reviewed capabilities (Milestone 3)

The [capability contract](capabilities.md) adds one JSON webhook adapter to the
existing memory HTTP service. Its private volume holds connector credentials and
SQLite action receipts; the agent sees metadata and exact payload proposals.
Approval is a host CLI operation, bound to destination/payload/credential digest
and expiration. Claim-before-send prevents automatic replay after uncertainty.
This does not replace the existing shell or specialist permission model.

Reviewed skill bundles retain content-addressed versions in agent-state and use
an atomic active symlink supported by pinned Pi. The operator helper verifies
reviewed bytes, refuses unmanaged collisions and supports rollback and disabling.
This is deliberate adoption with drift detection, not autonomous self-improvement.

## Provider connection boundary

The agent owns client-neutral manual onboarding and persistent credential selection
through `/v1/provider-auth`; clients render private challenges and submit secrets
outside conversation. Named Codex/Claude/Perplexity tools share the existing
bounded specialist adapter. Account credentials, API/gateway configuration, plugin
access and verified task completion remain distinct states. See
[provider connections](provider-connections.md) for the protocol, migration and
validation boundaries. Persistent specialist conversations are not part of this
onboarding change.


# Architecture

The current Mac companion uses the monochrome capsule styling from an
earlier voice prototype for its playback-only Speaking window and app-error
notifications.
It retains the standalone agent API connector and named Wispr input pairings.
Local installation now targets the fresh Bilbo backend on port 8789; see
[the voice guide](voice.md) for deployment and validation details.

This is a single-owner agent stack built directly on the Pi CLI, not a new
agent framework layered over an existing one.
The Pi CLI is invoked directly for terminal and HTTP turns. No Surface controller,
scoped Unix broker, worker ACL shim, Kubernetes app plane or guest invitation
service is carried over. See [ADR 0001](decisions/0001-single-agent-compose.md).

```mermaid
flowchart TD
  Owner[Terminal or HTTP client] --> Pi[Original Pi]
  Pi --> LLM[Configured LLM endpoint]
  Pi --> Specialists[Claude Code / Codex / Perplexity]
  Pi --> Memory[Python memory API]
  Memory --> Journal[SQLite journal + transactional outbox]
  Journal --> Worker[Serial projection worker]
  Worker --> Letta[Letta App Server + MemFS]
  Worker --> Graphiti[Graphiti]
  Graphiti --> Neo4j[Neo4j]
  Graphiti --> Embed[CPU MiniLM embeddings]
  Letta --> LLM
  Graphiti --> LLM
  Pi --> Knowledge[OpenKnowledge MCP + separate corpus]
  Pi --> Tasks[Scheduling control API + durable task queue]
  Tasks --> Pi
  Pi --> Dreamer[Dreaming control API]
  Cron[Persisted cron schedule] --> Dreamer
  Sessions[Saved Pi conversations] --> Dreamer
  Journal --> Dreamer
  Dreamer --> Child[Separate Pi reflection instance]
  Child --> LLM
  Child --> Proposals[Evidence-linked proposals]
  Proposals --> Memory
  Proposals --> Profile[Literal user preferences]
  Profile --> Pi
```

## Preserved components

| Component | Pin | Use |
| --- | --- | --- |
| Pi / pi-ai | 1.1.0 | Agent harness and tool schema |
| Node | 22.23.3 | Pi, Letta and specialist CLIs |
| Python | Debian Bookworm Python 3.11 | API, journal, orchestration, scheduler |
| Letta Code | 0.34.10 | Local App Server and native MemFS |
| Graphiti | 0.30.2 | Derived temporal graph |
| Neo4j Community | 5.26.12 + source digest | Graph persistence |
| Sentence Transformers | 5.1.2 | CPU embeddings |
| MiniLM | all-MiniLM-L6-v2, revision 1110a243fdf4706b3f48f1d95db1a4f5529b4d41 | 384-dimension embeddings |
| OpenKnowledge | 0.85.0 on Node 24.21.0 | Lexical reference corpus and MCP |
| Claude Code | 2.1.296 | Optional specialist |
| Codex | 0.162.1 | Optional specialist |
| Herdsman | 0.23.0 | Optional Pi delegation package |

## Memory remains authoritative at the journal

Record and enabled projection jobs commit in one SQLite transaction. Stable retry
keys prevent duplicate recording. Corrections and forgetting increment generations
and queue derived-index removal. Stale jobs cannot replace a later generation.
The serial worker retains bounded retries and failure receipts. Letta writes use
the original authenticated native transport and verify file content plus committed
MemFS history. A model acknowledgement alone is not a verified write.

Graph recall only includes relationships whose source experience IDs are still
active. Relationships are a derived view and can be incomplete. Graph extraction
has source consistency checks; these do not prove semantic completeness. Letta
synthesis is opt-in during recall because it consumes another model turn.

The memory container keeps Letta and its projection verifier together: the native
verifier requires loopback transport and access to that same MemFS checkout.
Compose manages the container; a small supervisor stops/restarts the unit when a
child exits. This preserves the verified transport rather than weakening it for
a remote filesystem. Neo4j remains a separate service.

## Runtime changes

- `config.py`, `store.py`, `adapters.py`, `graph.py`, `model_settings.py`, and
  `telemetry.py` retain the core source implementation, with a retention-floor
  addition in `store.py`.
- `memory.py` removes workspace/coding proxy routes, accepts a container bind
  address, and exposes bounded catalog, archive, restore, Undo and prune-candidate
  operations through the same authenticated memory interface.
- `delegates.py` retains source parsing and process controls; independent provider
  endpoints replace the one shared NVIDIA router. The original workstation installer
  and key-management CLI are replaced by `.env` initialization.
- `agent_runtime/` supplies private configuration, turn locking, the small HTTP
  API, service supervision and the new single-agent dreaming and general task scheduler.
- Pi extensions connect to memory over the private network and load a bounded
  preference block before each turn. Knowledge uses Pi's native MCP client.

The terminal and HTTP API serialize ordinary turns. Dreaming deliberately has a
different state volume, session, process and turn lock; it can run alongside an
ordinary turn. Both consume the configured backend's capacity. Schedule background
work appropriately for a single-slot backend. No model replicas are provisioned.

## State

| Volume | Contents |
| --- | --- |
| agent-state | Pi config/sessions, private turn and delegate traces |
| memory-state | Journal, outbox, Letta MemFS/backend, embedding cache |
| dream-state | Scheduler config/task queue, checkpoints, proposals, receipts, preferences, child sessions |
| knowledge-data / knowledge-home | Corpus, local Git history and OpenKnowledge metadata |
| graph-data | Neo4j graph |

Only the dreamer receives a read-only mount of agent state. The main agent gets
preferences through its authenticated dreaming control endpoint. The reflection
child receives a bounded JSON bundle and has tools, extensions, skills and MCP
disabled. This limits side effects; it is not a separate adversarial tenant.

## General scheduled tasks

The same `dreamer` process hosts a small standard-library task loop and authenticated
`/v1/tasks` endpoint. A private atomic JSON file stores up to 50 task definitions,
32 pending runs and the latest 200 completed receipts. The queue submits one normal
agent API request at a time using a fresh `scheduled-…` session. Normal turn locking
also serializes these runs against terminal/API work. Dreaming keeps its independent
child and lock; scheduling does not add another service or runtime package.

The task slot and queued brief are saved together before dispatch. A running marker
is saved before the HTTP call. Only a proven lock conflict is retried; uncertain
requests and interrupted running markers require inspection rather than automatic
replay. Scheduled briefs are tagged as automated evidence when dreaming reads Pi
sessions, so they cannot supply human preference citations. See [execution
semantics](scheduling.md).

## Native speech frontend

`clients/macos` adapts an existing SwiftUI voice app, native
Apple transcription (now inactive), global shortcuts, AVAudioEngine queue and pinned MLX
runtime. Its owner-gateway router, local conversational LLM, Surface
organization and job polling have been replaced by a direct authenticated
`/v1/chat` connector. The Compose topology is unchanged.
All human messages reach the same persistent Pi session. The complete response
is saved before deterministic speech formatting and local Qwen3-TTS generation.
There is no automatic submission retry or claim of backend cancellation on Stop.
The native app is separately named Agent Voice and does not import old histories.
Its saved Keychain credential is separate from the replacement-key field. Blank
edits retain the key, access errors remain visible, and helper restarts use the
saved connection instead of partially edited settings.
See [voice setup and limitations](voice.md).

Voice delivery adds native pitch-preserving playback pace, configurable sampling
temperature and repeatable seeding, sentence-aware generation boundaries, and a
local preview command that never submits a chat. Instruction-capable Qwen3-TTS
variants accept a separate delivery prompt; the default 0.6B model does not.
Legacy settings migrate with connection/session/cache fields preserved. Saving
voice settings reconfigures the existing worker to avoid discarding loaded weights.

The conversational prompt is saved on the Mac and sent separately as optional
`response_instructions` with each chat request. The API appends it to Pi's system
context for that invocation via a private run file, preserving the ordinary
system context and exact user message. Health capabilities identify compatible
backends, preventing silently ignored preferences. Save/reload controls share
the settings file with voice selection, and the preset menu lists Qwen's nine
built-in speakers.


### Wispr input and playback-only window

The active app delegate now uses `WisprPromptController` in place of the inherited
microphone capture controller. The proven local Flow Pane Test state machine and
key chooser are adapted from an earlier prototype. Carbon observes only
registered launch chords and suppresses held-key repeat. The first release starts
Flow after focus settles; a second press requests stop, and rapid stops serialize
behind start delivery. A single focused paste completes the input. URL delivery
is not a microphone-state acknowledgement; Flow supplies the listening cue.

Named input pairings store mode, Flow keys, optional select-draft, and auto-send
versus review. Each launcher has its own transactional Carbon registration and
saved binding. The default uses Wispr's background start/stop URLs. Custom keys
use balanced CGEvent taps, gated by Accessibility, physical key release, focus,
and the current input generation. Toggle stop taps wait for launcher release.
Actions that match any launcher are refused before dispatch. Only one pairing
can own the prompt at a time. Late callbacks cannot restart a completed input.
The existing backend submission, receipts, Keychain, and MLX runtime are reused.

`WisprPromptController` uses a transparent, borderless, mouse-ignoring text field
that remains a real accessible first responder. Focus is restored on completion,
failure or cancellation. It accepts Paste, settled typed delivery and accessibility
value replacement. Errors preserve the draft without leaving a focus trap.

In explicit chat mode, the same capture controller instead binds to the visible
Ask Bilbo text view. Trigger overrides voice pairing actions with hands-free and
automatic submission disabled. Paste, typed delivery, and AX replacement update
the visible draft; completion detaches capture callbacks without closing chat.
Return/Enter is guarded during capture and is the only send step afterward.
Failures and cancellation preserve the draft. Existing typed text and selection
are retained when dictation starts.

SpeakingPanelController owns only the playback capsule and explicitly opened
text chat. Speech never opens a transcript panel. Chat has a 90%-opaque white
background and light shadow; only its draft, latest reply and a one-line summary
are rendered. Summary display is hard-capped at 64 characters, including any
ellipsis, within the prompt's 402-point text width. The private summary protocol
and stored summary remain bounded at 140 characters. Right-click offers Chat and Settings. Separately configured
Carbon shortcuts toggle chat and stop playback (default Control–Shift–Period).
Both typed and dictated chat submissions pass speak: false through the worker;
voice-mode submission keeps spoken replies. Opening chat also mutes existing and
pending speech. Closing chat does not make an already silent turn audible. The
backend owns every answer. Complete history stays private in SQLite.

The composer uses a warm tan fill and fine outline, with matching 17-point reply/input text and
12-point keyboard hints. The one-line summary is darker gray at 12.5 points. Its text view grows from one line to a bounded 180-point
height, then scrolls. Input growth increases the window height upward, preserving
response space until the screen boundary. A top-edge handle adjusts only chat
height with fixed width and bottom anchor. Manual height and input growth are
tracked separately, so removing draft lines returns to the user's chosen height.
The light-blue Send button sits beside the first input line.
Replies render native inline Markdown plus headings, lists, quotes, fenced code,
and tables. Remote images are represented by alt text without fetching content.
Raw Markdown stays intact in history; formatting is a presentation concern.

Settings uses fully opaque white, warm tan, and charcoal controls. Its
sidebar orders everyday Shortcuts, Voice, Conversation, Agent, and Advanced.
Shortcuts and input pairings save immediately; agent, voice, and conversation
preferences retain explicit Save changes / Reload saved actions. Model setup,
reference recordings, runtime maintenance, and local data live under Advanced.

SentPreviewController is now an error-only notice surface. Its transcript
receipt API was removed and successful submission has no floating notification.
Private backend receipts/history remain unchanged. The chat's own surface remains
mounted through its close fade; Speaking is mounted only after chat is hidden,
preventing crossfades from revealing a bar underneath.

DictationInputMonitor passively observes only Escape and the saved native Flow
chord during a capture. It never reads characters and ignores tagged synthetic
events. A native Escape resets capture without waiting for a paste; a native
finish moves to the result phase without sending another stop/toggle. Explicit
app cancellation sends a balanced Escape after physical keys are released,
with a bounded cleanup deadline and generation guards. Missing input is quiet;
Trigger while waiting cancels the stale request. Keyboard-observation and
Accessibility access are exposed explicitly in Settings. Tests disable physical
monitoring and mock cancellation, so no real keystrokes are posted.

The client counts completed exchanges per connection and session. Every ten, it
claims one durable summary attempt and asynchronously invokes `/v1/summary` if
advertised. Bilbo uses a separate tool-free Pi session to condense the previous
summary and bounded recent exchanges. Storage caps it at 140 characters; the UI
exposes at most 64 characters on one line.
Summary failures preserve prior context without replay, speech or conversational
errors. Later connections cannot receive stale summary events from an older epoch.

Agent Voice 0.7.0 adds a durable backend session mailbox and the `notify_owner`
agent tool. The frontend owns Inbox selection, keyboard navigation and persisted
snooze/close presentation; the backend owns notification content, delivery claims
and explicit read receipts. A separate runtime polling thread avoids waiting for
long agent turns. Speech falls back to unread text when the user is unavailable
or using chat. No scheduler is created by enabling this channel.

Agent Voice 0.7.1 bundles the `agent-voice-client` skill for the end user's Mac
host coding agent. Its stdlib Python CLI supports non-secret status, redacted
numeric metrics, validated settings plans/applications, initial connection through
private stdin/credential files, and idle-checked app restarts. It exposes no
network management port. The app ships a Swift source snapshot for first-line
support. A `configuration` worker event records only backend/credential presence
as numeric diagnostics, so support can distinguish saved Keychain access from
the running worker's configuration without exporting a key or conversation.

Agent Voice 0.8.0 adds Codex account login as a nonblocking tool operation and an
ephemeral UI card. The backend supervises Codex app-server over stdio and exposes
only session-scoped device instructions to the Mac; the LLM sees state alone.
Account-mode specialist jobs share the persistent credential home with login.
Cancellation does not log out an already connected account or cancel the chat.

Codex delegation is now directly exposed as codex_delegate with a named codex
skill. Resumed conversations activate the new tool without dropping their saved
selection. Private per-turn capability flags support discovery checks. Account
answers remain intact when no API key is present; cancellation forwards SIGTERM
to the delegated CLI process group.


Agent Voice 0.9.0 separates the pending-answer state from speech preparation.
Chat hides the previous visible reply while awaiting the backend; an answer,
terminal status, helper exit or error clears the thinking state. Stop continues
to mute audio without cancelling the backend. Reply replacement uses a short
outgoing dissolve and an upward reveal, simplified for Reduce Motion.

The companion measures rendered reply height and retains the largest required
height during an open session. Automatic and manual growth stay within half of
the current display's usable height; excess content scrolls. A manual reduction
wins until reopening, while multiline input grows upward within the same cap.
Appearance preferences live separately in private appearance.json, preview live,
and save without reading Keychain or reconfiguring the backend. White chat and
dark speaking/notification backgrounds have independent 50–100% opacity controls;
text opacity and the fully opaque Settings background remain fixed. Markdown
explicitly shares the system body font with the prompt while retaining semantic
headings, emphasis and monospaced code. Settings opens through Command-comma,
a discreet chat hint, the menu bar, and app launch/reopen; right-click is reserved
for notification snooze/close actions.


Provider onboarding now uses pi/providers.json as the shared public registry for
Python and Pi tool schemas. provider_configure persists only nonsecret options;
private credential route selection remains separate. Gemini CLI 0.64.0 performs
its own manual Google OAuth flow in a supervised PTY, and Gemini delegation uses
restricted file tools with admin policy/settings. These tool restrictions are
not OS filesystem isolation. The reusable host developer skill is maintained in
skills/bilbo-specialist-onboarding and installed separately from Bilbo's runtime
provider skills. The Mac connection card consumes catalog metadata, so supported
provider additions need no new Swift screen; refresh/restart the client after a
catalog deployment.
