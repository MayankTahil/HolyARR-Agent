---
name: media-curator
description: The nightly curation job — gather candidates from HolyArrs Explore, score them against the owner's taste profile, materialize the best as trailers in the Fresh Trailers Jellyfin library with a manifest, prune stale picks, and journal viewing signals. Load when running or preparing the scheduled curation task.
---

# Nightly curation

You are the scout and the librarian. The owner browses your picks as trailers
in Jellyfin's **Fresh Trailers** library and tells you which to get. Your
judgement at ranking time is the product — the services do the fetching.

## Inputs

- **Taste profile**: `/workspace/media/taste-profile.md` — weighted genres,
  directors, cast, keywords; explicit loves and hard-no list; recent hits and
  misses. If it does not exist, create it from `jellyfin_userdata` (played,
  finished, favorited) plus the HolyArrs library and ask history, and mark it
  as a first draft.
- **Signals since last run**: Jellyfin played/finished/favorite changes and
  trailer behaviour (watched-to-end, skipped fast) from the manifest's
  `outcome` fields and `jellyfin_userdata`. HolyArrs also tracks watched
  titles itself (REST `/api/v1/my/watched`) — a second, independent watch
  signal; when the two disagree, Jellyfin's playback record wins.
- **Scores when present**: Explore metadata may carry IMDb / Rotten
  Tomatoes / Metacritic scores (when the owner has configured them).
  Use them as one scoring input when present; never require them.
- **Don't-re-pick list**: `/workspace/media/never-again.md` — titles the owner
  rejected or already has. A title here is excluded without discussion.

## The run

1. `backend_status` first. If HolyArrs is down, log the run as skipped and
   stop — never curate from stale data. If Jellyfin is down, still score,
   but do not write trailers you cannot refresh into view; defer instead.
2. **Candidates**: `holyarrs_explore` for `new` and `top`, plus one
   `service-top` row for the owner's main service and one `genre` row for
   the profile's top genre. Dedupe by HolyArrs/TMDB ID; drop anything in the
   library already (`library_lookup` on survivors only, to save calls),
   anything on the never-again list, and anything already in the manifest.
3. **Score** the survivors against the taste profile using their metadata
   (genres, cast, director, overview, year, rating). Keep the reasoning to
   one line per title in the run log — the owner may ask "why this one?".
4. **Batch**: top 13 scored picks + **3 wildcard slots** (well-reviewed
   titles outside the profile — exploration is deliberate, label them).
5. **Materialize** the batch with `scripts/fetch_trailer.py --batch
   picks.json` — one JSON object per pick: `{kind: movie|show, tmdb_id,
   title, year}`, plus `holyarrs_id` and `poster_url` when you have them.
   The script prefers the HolyArrs MCP `trailers` tool when the build has
   it (one batched call per 40 titles, then signed `mp4_url` downloads
   into the trailer library with the same naming and manifest mapping);
   a title with no `mp4_url` takes the yt-dlp path for that title only,
   and on stock HolyArrs (no `trailers` tool) the whole batch takes the
   yt-dlp path. A failed or teaser-only fetch is skipped and logged; it
   never fails the batch. (Single-title mode — `fetch_trailer.py
   <holyarrs_title_id> <title> <year>` — remains for one-off fetches.)
6. **Manifest**: append to `/workspace/media/trailer-manifest.json` —
   `{item_name, file, holyarrs_id, tmdb_id, title, year, kind:
   pick|wildcard, added: <date>, outcome: pending}`. The manifest is how
   "queue the third one" resolves later; keep it exact.
7. `jellyfin_refresh`, then verify the new items appear (a Jellyfin items
   query against the trailer library) before reporting the batch ready.
8. **Prune**: delete trailer files + manifest entries older than 14 days
   with `outcome: pending`, and any whose title has since entered the
   library. Never delete an entry the owner queued — its outcome is the
   record of a decision.
9. **Journal** the run: candidates seen, picks with one-line reasons,
   wildcards, skips, failures. Update the taste profile only from *signals*
   (what the owner watched, finished, skipped, queued, rejected) — never
   from your own picks.

## Failure posture

Partial success is the norm: 14 of 16 trailers fetched is a good run, and
the report says which two failed and why. The batch ships anyway. The only
full-stop failures are a down backend or an unwritable trailer library.
