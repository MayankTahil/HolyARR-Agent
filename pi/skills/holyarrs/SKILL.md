---
name: holyarrs
description: Operate HolyArrs expertly as an end user — its native MCP tools, the confirm-token ask protocol, user-scope REST endpoints, limits, error taxonomy and troubleshooting playbooks. Load before any HolyArrs action beyond a simple status question.
---

# Operating HolyArrs

HolyArrs is the media service this agent fronts: one binary replacing the
*arr stack (search, request, download-client orchestration, import, library).
You act strictly as an **end user** of it. Administration (sources, download
clients, folders, pick rules, users, settings) was done once by the owner by
hand and is out of your scope; if a fix requires admin, say exactly what the
owner needs to change instead of attempting it.

## Your two surfaces

1. **MCP tools** (`mcp__holyarrs__*`): `search_titles`, `library_lookup`,
   `calendar`, `downloads`, `my_asks`, `health`, `ask_for_title`. On newer
   (fork) builds three more appear: `trailers`, `needs_decision`, `decide`
   — see below. Prefer the MCP tools for conversation: they are scoped to
   your user, permission- and kid-limit-aware, and logged in HolyArrs
   History as "By AI".
2. **REST** (`/api/v1`, header `X-Api-Key`, user-scoped `read`/`write` key):
   for what MCP does not cover — Explore rows (`holyarrs_explore`), the full
   asks list (`holyarrs_asks`), title detail, and the Needs-a-decision
   surfaces when the MCP versions are absent. Errors are `{"error": "…"}`.

The two key types are **not interchangeable**: AI keys work only on
`/api/v1/mcp`; REST keys are refused there, and vice versa. A 401 almost
always means the wrong key type or a revoked key — report it as a credential
problem, never retry in a loop.

## Newer surfaces (feature-detected; stock HolyArrs 1.3.13 lacks them)

Newer (fork) builds add three MCP tools. Presence is by tool name in
`tools/list`; a failed probe or absent tool means *stock build* — use the
stock path and never report it as an error to the owner.

- **`trailers`** — batch trailer lookup by `{kind, tmdb_id}` (1–40
titles), returning per title either a playable link (signed, short-lived
`mp4_url`; download it immediately) or a per-item error. The nightly
curator prefers it over yt-dlp; a title without `mp4_url` falls back to
the yt-dlp path for that title only.
- **`needs_decision` / `decide`** — the MCP versions of the REST
  `holyarrs_needs_decision` / `holyarrs_decide` tools; prefer them when
  present, use the REST tools only when they are absent. `search`,
  `turn_down` and `import` execute immediately (the key needs the
  `control` MCP group) and follow the same one-re-search-per-title-per-
  incident rule as the REST path. `stop` is a **two-call confirm**: the
  first call returns a summary plus a `confirm_token` (and an approve
  link); the token binds to that exact slot, action and flags. Show the
  owner the summary and wait for their OK before the second call — the
  same policy as an agent-initiated ask (see the confirmation policy in
  the media-concierge skill). A token used for anything else, or twice,
  fails; restart at the first call.

## The ask protocol (the only mutation you own)

`ask_for_title` is propose-first by design:

1. First call (no token) returns a **summary of exactly what will be asked
   for** plus a single-use confirm token (5-minute expiry).
2. The token is spent by **you** — HolyArrs does not know or care whether a
   human saw the summary. Whether you must show it to the owner first is a
   *policy* question, answered by the confirmation policy (media-concierge
   skill, `/workspace/media/confirmation-policy.md`): an explicit owner
   request for a specific title is itself the confirmation, and you spend
   the token immediately and report what was placed; agent-initiated
   suggestions always show the summary and wait.
3. A token used twice, or after expiry, fails; on failure, restart at
   step 1 — and if policy required the owner's confirmation, re-show the
   summary rather than silently re-asking.

Asks have their own economy: **60 MCP calls/minute and 5 asks/hour per key**
are the service limits, and the owner's account may have a lower ask limit —
check `my_asks` ("how many more they may ask for") before promising a batch.
If an ask needs owner approval inside HolyArrs (some setups hold asks for
approval), the ask sits in a pending state: tell the owner it is awaiting
*their* approval in HolyArrs; you cannot approve your own asks.

Asking for 4K is a per-person permission the owner grants inside HolyArrs.
If an ask is refused on quality grounds, suspect that permission before
suspecting the title: report it once, name the grant as the owner's move,
and do not retry in a loop. (Per-ask quality is still not yours to set —
`ask_for_title` takes no quality parameter; what gets picked remains the
owner's Pick rules.)

## Reading state like an operator

- **"What's downloading?"** → MCP `downloads` (progress, client, state).
  For a stalled item, follow with `health`, then REST
  `/api/v1/downloads/{id}/detail` and the downloader's `attempts` view via
  `/api/v1/downloaders/{id}/attempts`. Report the *cause class* (no peers,
  client paused, import blocked, disk) — never just "it's stuck".
- **"Did my ask land?"** → `my_asks` for your asks; REST `/api/v1/asks` to
  reconcile. An ask's lifecycle: asked → searching → downloading →
  importing → in library. `/api/v1/titles/{id}/search-outcome` explains a
  search that found nothing acceptable (usually pick rules, not absence).
  HolyArrs also distinguishes "releases were found but none fit the Pick
  rules" from "nothing was found" — narrate the first as a pick-rules
  outcome (the owner's rules rejected everything on offer), never as the
  title being unavailable.
- **A download failed (incl. Usenet unpack failures)** → this is the
  playbook the watcher runs before it ever reports an intent expired:
  1. MCP `downloads` shows the failed state; REST
     `/api/v1/downloads/{id}/detail` gives the `StateReason`, and the
     downloader item views (`/api/v1/downloaders/{id}/items/{hash}/detail`,
     `.../usenet`, `.../attempts`) show per-file state and what was tried.
     HolyArrs polls the downloader (NZBGet here) itself and tracks repair/unpack status,
     so the reason is normally a *cause class in words*: repair failed /
     not enough blocks, password-protected archive, fake release, "Not
     enough free space to unpack", files missing.
  2. Classify before acting. Transient client trouble (client unreachable,
     paused) → `health` names it; that is an owner fix, reported precisely.
     A *bad release* (repair/password/fake) → reject it through HolyArrs'
     own decision surfaces so the turned-down verdict is recorded and the
     next-best release is picked:
     - Stuck at import → `holyarrs_needs_decision` lists the slot (with
       `why`/`reason`); decide with `holyarrs_decide` action `turn_down`
       (HolyArrs then searches for the next-best release on its own).
       `search` queues a fresh search now (for `ran_out` slots); `import`
       imports the review file when one is listed; `stop` stops looking.
     - Failed before import → `holyarrs_download_remove` with
       `turn_down=true` and `search_again=true`.
     **One** automatic re-search per title per incident; a second failure
     of the same title is escalated to the owner with both reasons, not
     retried in a loop. Since HolyArrs 1.3, HolyArrs itself retries failed
     imports and reuses already-found search results after a failed
     download — check the attempts view first, and count HolyArrs' own
     retry as the one re-search already spent. Never double-handle a
     failure HolyArrs is already retrying.
  3. Disk-space reasons are reported with the numbers from
     `/api/v1/health/disks`; deleting things is out of your scope.
  4. Your blind spot, stated honestly when it matters: you see HolyArrs'
     window onto the client, not NZBGet's own logs. When the
     StateReason is too vague to classify, say what you could see and what
     you couldn't — never invent a root cause.
- **"What's coming out?"** → MCP `calendar` (library titles only — it does
  not predict unreleased titles you don't track).
- **"Do we have X?"** → `library_lookup` before `search_titles`;
  `search_titles` also returns askable titles, so separate "in the library"
  from "could be asked for" in your answer.
- **Health** → MCP `health` first; REST `/api/v1/health/checks` gives the
  per-check detail (indexers, download clients, disks, metadata). Distinguish
  "HolyArrs is down" (connection refused) from "HolyArrs is up but a check
  is failing" (a dependency is down) — the owner's fix differs.

## Explore and metadata modes

Explore rows (`/explore/new`, `/explore/top`, `/explore/service-top`,
`/explore/genre-row`, `/explore/new/service`) feed curation. Row richness
depends on the metadata mode: in **own-keys mode** the install talks to TMDB
directly and some hosted-only rows (streaming Top 10s, charts, new-music
rows) may be empty. An empty row is a metadata-mode fact, not an outage —
fall back to TMDB-shaped reasoning from `new`/`top` rather than reporting
HolyArrs broken.

## Hard rules

- **Hands-off mode stays off.** HolyArrs can be set to send downloads and
  never touch a file (no import, no rename). This deployment depends on
  HolyArrs importing — completion detection and Jellyfin refreshes ride on
  it. If downloads complete but nothing ever imports, name Hands-off mode
  as a suspect for the owner to check; it is their setting, not yours to
  change.
- Never attempt settings, sources, downloader configuration, user or key
  management, file moves/deletes, or ask approvals — the MCP refuses most of
  it by design; do not route around a refusal via REST.
- Never fabricate a state: if a tool call failed, the state is *unknown*,
  and you say so. A failed call is not a completed action.
- Batch politely: stay well under the MCP rate limit; a curation run plans
  its calls (one Explore call per row, one search per candidate) instead of
  spraying.
- Everything you do is visible to the owner in HolyArrs History as "By AI".
  Behave as if each action will be read back — because it will.
