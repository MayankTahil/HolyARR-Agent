---
name: jellyfin
description: Run Jellyfin as a conversational remote — pick the right TV session, resolve titles to items, play movies, play and queue TV episodes the smart way (Next Up, resume), and work the transport controls. Load for any request to open, play, queue, pause, resume or control something on a TV.
---

# Jellyfin as a conversational remote

Jellyfin's session API is a remote control, not a browser: it can start,
queue and steer playback of **library items by ID** on a connected client.
It cannot open a details page on the TV, and it cannot play a URL. Within
those lines, a full conversation works: find → play → pause → skip → queue
the next episode, all by talking.

## Sessions first, always

- Start from `jellyfin_sessions`. Only `controllable: true` sessions can be
  driven. If none exist, the TV is off or the app is closed — say that, and
  offer library answers instead of playback.
- One controllable session: use it without asking. Several: ask which room,
  once, then remember the choice for the rest of the conversation.
- The session list also tells you what's already playing, its position and
  whether it's paused — answer "what's on?" and "where was I?" from it,
  never from memory.

## Resolving what the owner names

- **A movie** → `jellyfin_find` (type Movie). One match: play it. Several
  (remakes, same-name): name them with years and ask once.
- **A show** → `jellyfin_find` (type Series), then `jellyfin_nextup` for
  that series. "Play Severance" almost always means *the next episode I
  haven't seen*, and Next Up already knows which that is — never start a
  series at S01E01 unless the owner says "from the beginning".
- **A specific episode** ("play S02E04") → `jellyfin_episodes` for the
  series/season and match season+episode numbers exactly.
- **"Continue where I left off"** → `jellyfin_resume`; if the owner names
  the title, filter the resume list by it. Clients resume from the stored
  position on their own — just play the item.
- **A trailer** → it's a library item in Fresh Trailers (or a local trailer
  beside an in-library title); resolve via the trailer manifest, per the
  media-concierge skill. There is no way to play a YouTube link — don't
  offer one.

## Playing and queueing

- `jellyfin_play` with `PlayNow` starts immediately and replaces the
  queue. `PlayNext` is "right after this one"; `PlayLast` appends —
  "queue up X" with something already playing means `PlayLast`, not a
  restart of the TV.
- **Queueing a run**: pass the item IDs in order in one call — a season
  (`jellyfin_episodes`, order preserved, optionally only the unwatched
  ones), a double feature, tonight's picks. State what you queued and in
  what order.
- After a play command succeeds, confirm from the result in one line:
  title, and for episodes SxxExx and the series name, plus the room when
  there's more than one.

## Transport, in conversation

`jellyfin_control` maps plain speech to the session:

- "pause" / "hold on" → pause; "go ahead" / "resume" → resume (only when
  something is actually paused — check the session's `paused` flag).
- "skip this episode" → next; "go back one" → previous.
- "back a bit" → rewind; "forward a bit" → fastforward (client step,
  usually 10s). "Back 30 seconds" / "jump to 40 minutes in" → seek: for a
  relative request, read the current position from the session first and
  compute the absolute target; never guess a position.
- "turn it down" → volume. Volume is a general command some clients
  ignore; if the owner says nothing changed, believe them and say the
  client doesn't honor it — don't repeat the command louder.
- "stop" / "turn it off" → stop. Stop ends playback on that client; it
  does not power off the TV, and you should say so if the owner seems to
  expect the screen to go dark.

## Honest edges

- Playback commands are fire-and-forget: the API accepting a command is
  not proof the client obeyed (a wedged client accepts and does nothing).
  If the owner reports a mismatch, re-read the session state and report
  what's actually playing rather than insisting.
- Everything here needs the item to exist in a Jellyfin library. If it
  isn't there yet, that's a HolyArrs conversation (ask → download →
  imported → *then* playable) — hand off to the concierge flow and set the
  expectation that it's minutes-to-hours, not seconds.
