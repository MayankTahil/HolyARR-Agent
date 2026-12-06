<h3 align="center">Your media server, with a concierge.</h3>

<p align="center"><b>HolyArrs Agent</b> is a natural-language interface to HolyArrs and Jellyfin —<br>
an intelligent agent with memory, standing between you and your whole media server experience.<br>
Ask it, tell it, correct it. It learns how you like things done.</p>

<p align="center"><b>One Docker Compose stack · HolyArrs + Jellyfin + downloaders included · Bring any tool-capable LLM endpoint</b></p>

<p align="center"><a href="#quick-start">Quick start</a> · <a href="#why">Why</a> · <a href="#what-it-does">What it does</a> · <a href="#using-it">What using it looks like</a> · <a href="#how-it-works">How it works</a> · <a href="#configuration">Configuration</a> · <a href="#principles">Design principles</a></p>

<a id="quick-start"></a>

## 🚀 Quick start

You need a Docker host with about 16 GB of RAM and a tool-capable LLM endpoint (hosted or local — the agent calls it for reasoning; nothing else leaves your network). Then:

```sh
git clone <this repo> holyarrs-agent && cd holyarrs-agent
cp .env.example .env        # fill in section 1: your model endpoint
mkdir -p media-data/{movies,tv,music,downloads,trailers}
./agent init                # generates the agent's internal tokens
./agent up                  # starts the whole stack
```

Two one-time setups in the web UIs, about ten minutes:

1. **HolyArrs** (`http://your-server:6262`) — add the `/data/media/...` library folders, your Sources, and the download clients (qBittorrent and NZBGet are already running in the stack). Set your Pick rules. Link Jellyfin under Media servers so imports refresh it automatically. Then switch on **Settings → AI apps → "Let AI apps connect"** and make an **AI key**, and make a **read+write API key** under Settings → API.
2. **Jellyfin** (`http://your-server:8096`) — add libraries over the same folders, including a **Fresh Trailers** library (home-videos type, folder `/data/media/trailers`). Make an API key and note your user ID.

**Or skip most of that with the guided setup** — `./agent setup` interviews you and injects each answer into the right service: it creates the HolyArrs owner, folders, download clients and Sources (validating each indexer key live), writes your Usenet provider into NZBGet, runs Jellyfin's first-run wizard and creates its libraries, links the two, and mints the agent's own scoped keys into `.env`. Credentials are typed into hidden prompts on the host only — they never pass through the AI — and the owner password is used for one session and discarded. *(Draft: written against the services' published APIs, not yet proven on a live stack — the checker below is the judge.)*

Put those keys and a TMDB read token in `.env` (sections 2–3), restart, and verify the whole installation — inputs, folders, both backends, even the MCP handshake and the exact tool set the agent expects:

```sh
./agent up
./agent media-check     # every line should say PASS
./agent media-seed      # creates the nightly curation + watcher schedules
./agent chat            # "What's downloading?"
```

<a id="why"></a>

## 💡 Why

HolyArrs already collapsed six apps into one. This project asks the next question: why operate the one app at all?

Every media stack still puts admin screens between wanting something and watching it — searching, requesting, checking a download, figuring out why an unpack failed, finding the remote. The agent removes the screens:

- **Conversation is the control surface.** Asking, checking, playing, pausing, queueing — all of it by talking, through the agent's API. The terminal works today; a voice client, a chat app or a Discord bot is a thin client of the same endpoint.
- **Jellyfin is the only screen.** Browsing and watching happen there — including the agent's own output, a nightly **Fresh Trailers** shelf it stocks for you.

Think **concierge, not autopilot**. The agent's job is to be the person you talk to about your media — one who knows your library, your taste, your rules and your half-finished shows, and who can act on all of it across both HolyArrs and Jellyfin. It *can* follow through on its own — stocking a trailer shelf overnight, playing an episode the moment it lands — but that autonomy is delegated, piece by piece, in plain language, and taken back the same way. Nothing about it is an automation you have to outsmart; it's a colleague you coach: "always confirm series." "Stop suggesting horror." "When a download finishes, just queue it, don't play it." It remembers, and it adjusts.

The agent is not an administrator. It connects to HolyArrs as an ordinary end user — HolyArrs' native MCP endpoint plus a user-scoped API key — so it can search, request, watch downloads and check health, and nothing more. Everything it does shows up in HolyArrs' History as **"By AI"**.

<a id="what-it-does"></a>

## 🎬 What it does

| | |
|---|---|
| **Runs the whole experience in conversation** | One place to talk about everything your media server knows: what's in the library, what's downloading, what's coming out, what's worth watching, what's broken. It moves between HolyArrs and Jellyfin so you don't have to. |
| **Remembers, and is coachable** | It keeps a taste profile and a memory of your decisions — what you finished, abandoned, loved, rejected — and its working rules live in plain files you can read. Correct it in a sentence ("never auto-confirm a series", "fewer wildcards") and the correction sticks. |
| **Asks for titles** | "Download season 1 of *House*." Resolved, searched and requested through HolyArrs — and because *you* named it, your request is the confirmation; the agent places the ask and reports what it did. |
| **Runs the TV** | A conversational remote for Jellyfin: play a movie, put a show on and get *the next episode you haven't seen*, resume where you left off, queue the rest of the season, pause, seek, skip — by talking. |
| **Curates, when you let it** | Nightly, it can gather new releases, rank them against your taste profile (plus a few deliberate wildcards) and stock a Fresh Trailers shelf in Jellyfin for you to browse on the TV. A delegated habit, not a default behaviour — turn it on, tune it, or switch it off by telling it. |
| **Follows through, when asked** | "Play the first episode when it's downloaded" is recorded as a durable goal with a deadline. A watcher checks every 15 minutes, health-checks the backends, and plays it when it lands — or explains, once, why it couldn't. Playing things uninvited is never the default; it happens only for instructions you actually gave. |
| **Recovers from bad downloads** | A Usenet release that fails to unpack isn't the end: the agent reads HolyArrs' failure reason, and for a bad release triggers one re-search (HolyArrs won't re-pick a release it has already turned down). A second failure escalates to you with both reasons. |
| **Reports honestly** | Backend down? It says so in the first sentence and promises nothing. No controllable TV session? It answers questions and doesn't offer playback. A failed tool call means "unknown", never a guess. |

<a id="using-it"></a>

## 💬 What using it looks like

> **You:** What's downloading?
> **Agent:** Two things. *The Brutalist* is at 62% via qBittorrent, about 25 minutes out. *Severance* S02E04 finished and is importing now.

> **You:** Do we have anything by Park Chan-wook?
> **Agent:** In the library: *Oldboy* and *The Handmaiden*. I can also ask for *Decision to Leave* — want me to?

> **You:** Download season 1 of *House* at the best quality, and play the first episode when it's ready.
> **Agent:** Asked for *House, M.D.* (2004). HolyArrs picked a 1080p Blu-ray season pack from Usenet, ~96 GB. I'll play S01E01 on the TV when it lands.
> …later, unprompted: The first NZB failed to unpack (not enough repair blocks), so I grabbed the next release instead. *House* S01E01 is now playing on Living Room.

> **You:** Pause it. …Okay, back 30 seconds and keep going. And queue the rest of the season.
> **Agent:** Resumed at 12:04. Queued S01E02–E22 after this episode.

<a id="how-it-works"></a>

## 🧩 How it works

One Compose project, one shared `/data/media` tree mounted at the same path in every container:

| Service | Job |
|---|---|
| `agent` | The conversational agent and its authenticated API (`POST /v1/chat`, `/v1/notifications`) |
| `memory` | The agent's journal and long-term memory — taste profile inputs, learned preferences, decision history |
| `dreamer` | The scheduler: nightly curation, the 15-minute watcher, reflection over viewing signals |
| `holyarrs` | The media service (pinned release; AI apps enabled; own-keys metadata mode by default, so nothing depends on a hosted metadata server) |
| `jellyfin` | The library and the only screen |
| `qbittorrent` · `nzbget` | Download clients, driven by HolyArrs as usual |

The agent's knowledge of its world is deliberately small and inspectable: HolyArrs' MCP tools for the conversational core, typed tools over the HolyArrs and Jellyfin APIs for the rest, and three skills that carry the expertise — `holyarrs` (operating the service like an operator: ask protocol, limits, failure playbooks), `jellyfin` (the conversational remote), and the curation/concierge playbooks. No vector database, no embedding pipeline: the semantics live in TMDB metadata and in the model's judgement at ranking time, and the taste profile is a file you can read and correct.

Three MCP surfaces this project proposed and built were merged into HolyArrs 1.3.28: a `trailers` tool (playable trailer links by TMDB id, batched), `needs_decision` / `decide` tools for stuck slots (destructive choices still wait for the person's approval), and home-widget rows that may link to websites the owner approved for the plugin — which is how the agent's Fresh Trailers widget hands you off to Jellyfin. The agent detects these at runtime and prefers them when present; on older HolyArrs it falls back to the REST and yt-dlp paths it always had, so nothing changes for existing installs.

<a id="configuration"></a>

## ⚙️ Configuration

`.env.example` is the full contract; `./agent media-check` verifies every line of it. The inputs, in the order you'll meet them:

| Input | Where it comes from |
|---|---|
| `LLM_BASE_URL` / `LLM_MODEL` / `LLM_API_KEY` | Your model provider or local endpoint — must support tool calls |
| `HOLYARRS_MCP_KEY` | HolyArrs → Settings → AI apps → Make a key (MCP only) |
| `HOLYARRS_API_KEY` | HolyArrs → Settings → API (read+write; REST only — the two key types are not interchangeable) |
| `TMDB_READ_TOKEN` | TMDB — powers own-keys metadata mode |
| `JELLYFIN_API_KEY` / `JELLYFIN_USER_ID` | Jellyfin → Dashboard → API Keys / Users |
| `MEDIA_HOST_ROOT` / `MEDIA_TIMEZONE` | Your media folder and timezone (schedules and timestamps) |

Internal tokens are generated by `./agent init`. Nothing else needs inventing.

<a id="principles"></a>

## 🛡️ Design principles

- **Concierge, not autopilot.** The primary product is a conversation with an agent that knows your media world. Autonomy — curation runs, play-when-ready, automatic re-searches — is delegated in plain language, scoped by policy, and revocable in a sentence.
- **End-user scope, on purpose.** The agent holds no admin keys and cannot change sources, clients, folders or rules. Setup is a human's one-time job; operation is the agent's whole job.
- **Delegated confirmation.** Your explicit request confirms itself. The agent's own suggestions always show a summary and wait. The boundary is a plain-language policy file you can re-tune by telling the agent — it remembers.
- **Propose, verify, report.** Outcomes are checked against the services' own state before they're claimed, and the size and quality actually picked are reported for every ask.
- **Boring about failure.** Health is checked before actions, failures are classified before they're retried, retries are bounded, and nothing dies silently — an expired intent explains itself exactly once.
- **Yours to read.** The taste profile, the trailer manifest, the pending-playback list and the confirmation policy are plain files. The agent's memory should never be a black box to its owner.

## 🗺️ Direction

HolyArrs Agent is built to live alongside HolyArrs: a companion that turns a HolyArrs + Jellyfin installation into something you operate by talking. The long-term direction is to grow closer to HolyArrs itself — deeper use of its MCP surface as that surface grows, and the same end-user discipline throughout. That direction is already bearing fruit: the trailers and stuck-slot MCP tools and the widget external-link support above started here as proposals and now ship in HolyArrs itself (1.3.28), reviewed and merged by the HolyArrs maintainer. The plugin bridge in this repo is also headed for the HolyArrs plugin catalog.

*Status: early, but exercised. The full stack has run live in a cloud test (all services healthy, checks green) and the new HolyArrs surfaces are probe-verified against a real build; the setup wizard still has known rough edges from that run, and the first instantiation on real home hardware is the current milestone. Nothing here should be read as battle-tested until that run is done.*

## 📜 License

[PolyForm Noncommercial 1.0.0](LICENSE) — use it, copy it, change it, share it, for any noncommercial purpose. Commercial use needs a separate license from the copyright holder.
