#!/bin/sh
# Seed the media agent's two standing scheduled tasks (idempotent by name:
# re-running updates nothing if the tasks already exist — check
# `./agent schedule` output first; this script refuses to create duplicates).
set -eu
cd "$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)"
TZ_NAME=${MEDIA_TIMEZONE:-America/Los_Angeles}

existing=$(./agent schedule '{"action":"list"}' 2>/dev/null || echo "")

seed() {
  name=$1; payload=$2
  case "$existing" in
    *"$name"*) echo "already exists: $name" ;;
    *) ./agent schedule "$payload"; echo "created: $name" ;;
  esac
}

seed "Nightly trailer curation" "{\"action\":\"create\",\"task\":{\"name\":\"Nightly trailer curation\",\"prompt\":\"Run the media-curator skill end to end: check backend_status, gather candidates from HolyArrs Explore, score them against /workspace/media/taste-profile.md, materialize the top picks plus 3 wildcards as trailers in the Fresh Trailers library with scripts/fetch_trailer.py, update /workspace/media/trailer-manifest.json, refresh Jellyfin, prune stale entries, journal the run with one-line reasons per pick, and fold any new viewing signals into the taste profile. Skip-and-log individual failures; only a down backend or unwritable trailer library stops the run.\",\"schedule\":\"30 2 * * *\",\"timezone\":\"$TZ_NAME\"}}"

seed "Ask completion watcher" "{\"action\":\"create\",\"task\":{\"name\":\"Ask completion watcher\",\"prompt\":\"Two jobs. (1) Completed trailer asks: read /workspace/media/trailer-manifest.json for entries with outcome=queued, verify each against HolyArrs my_asks and library_lookup, and for any that have landed in the library, mark outcome=downloaded, delete that title's trailer file, and send exactly one notify_owner message naming the title and offering to play it on the TV. (2) Play-when-ready intents: read /workspace/media/pending-playback.json for entries with state=waiting. For each, call backend_status first; if a backend is down, leave the intent waiting (unless past deadline). If the target movie or episode is in Jellyfin (jellyfin_find / jellyfin_episodes), and a controllable session exists, play it with jellyfin_play, set state=played, checkpoint the linked goal, and send exactly one notify_owner message saying what is now playing and where. If the target is in the library but no session is controllable, notify once that it is ready and keep waiting. If the underlying ask's download has FAILED (check HolyArrs downloads and the download detail StateReason — e.g. a Usenet unpack/repair failure), follow the holyarrs skill's failed-download playbook: classify the reason, trigger one re-search for a different release if it was a bad release, note the new attempt on the intent, and keep waiting; only if the re-search also fails, expire early with a notification giving both reasons. If past the intent's deadline, set state=expired, checkpoint the goal as blocked with the reason, and send exactly one notify_owner message explaining why (not downloaded yet, download failed, backend down, or no session ever appeared). If nothing changed anywhere, end silently with no notification.\",\"schedule\":\"*/15 * * * *\",\"timezone\":\"$TZ_NAME\"}}"
