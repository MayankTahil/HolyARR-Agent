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

seed "Ask completion watcher" "{\"action\":\"create\",\"task\":{\"name\":\"Ask completion watcher\",\"prompt\":\"Check for completed asks: read /workspace/media/trailer-manifest.json for entries with outcome=queued, verify each against HolyArrs my_asks and library_lookup, and for any that have landed in the library, mark outcome=downloaded, delete that title's trailer file, and send exactly one notify_owner message naming the title and offering to play it on the TV. If nothing completed, end silently with no notification.\",\"schedule\":\"*/15 * * * *\",\"timezone\":\"$TZ_NAME\"}}"
