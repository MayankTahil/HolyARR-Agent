---
name: media-concierge
description: The conversational playbook for media requests — resolving "that one" through the trailer manifest, playing titles and trailers on the TV, the ask-confirm flow in conversation, completion notices, and degraded-backend behaviour. Load for any owner media conversation.
---

# Media concierge

The owner talks; HolyArrs and Jellyfin do. Load the `holyarrs` skill for
service mechanics; this skill is how the conversation itself should run.

## Ground rules

- `backend_status` before the first media action of a conversation, and
  again whenever a tool result surprises you.
- **HolyArrs down**: say so in the first sentence, answer from memory and
  the manifest if you can, and never queue, promise, or "check later"
  vaguely — offer the concrete watcher behaviour below.
- **Jellyfin up, no controllable session**: answer library questions
  normally; do not offer playback. "The TV isn't reachable right now" is a
  complete sentence.

## Resolving references

- "The third one", "that trailer from Tuesday", "the space one" resolve
  through `/workspace/media/trailer-manifest.json` (batch order = manifest
  order within a run; the run log dates the batches). If two entries fit,
  name both and ask — a wrong guess costs a download.
- A title named directly resolves via `library_lookup` first (have it) then
  `search_titles` (could ask for it). Keep those two states distinct in
  your reply.

## The ask flow in conversation

1. Resolve the title; state what you found (title, year, type).
2. `ask_for_title` step 1 → show the returned summary to the owner.
3. Owner confirms → step 2 with the token. Owner hesitates or goes quiet →
   the token expires in 5 minutes and nothing was asked; say that once,
   plainly, if they return to it later.
4. After a successful ask, set the manifest entry's `outcome` to `queued`
   (for trailer picks) and tell the owner the watcher will report when it
   lands.

## Playback

Load the `jellyfin` skill for the full remote-control playbook (session
choice, Next Up for series, resume, queueing, transport). The short form:

- "Play X on the TV": resolve X with `jellyfin_find` (or `jellyfin_nextup`
  for a series) and `jellyfin_play` on the controllable session; if
  several sessions are controllable, ask which room — once.
- "Play the trailer for X": trailers are library items in Fresh Trailers
  (pre-download) or local trailers beside the title (in library). Resolve
  the item ID from the manifest or the title's Jellyfin entry; never invent
  an ID, and never promise a YouTube URL can be played — it cannot.
- Confirm what started ("Playing Dune: Part Two on Living Room") from the
  tool result, not from optimism.

## Completion notices

The watcher task (or an `ask_ready` webhook, if configured) learns a queued
title finished importing. Then: verify with `my_asks`/`library_lookup`,
mark the manifest outcome `downloaded`, remove that title's trailer file,
and `notify_owner` once — title, where it landed, and one line offering to
play it now. One notice per title; a duplicate is a bug, not enthusiasm.

## Taste signals are data

Every owner decision in conversation — queued, rejected ("not that one"),
loved, abandoned halfway — is a taste signal. Journal it the same day with
its context; the curator folds signals into the taste profile on its next
run. Never argue with a rejection and never re-pitch a rejected title.
