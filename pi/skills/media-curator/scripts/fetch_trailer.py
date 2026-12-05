#!/usr/bin/env python3
"""Fetch title trailers into the Fresh Trailers library.

Single title (stock path, unchanged):
    fetch_trailer.py <holyarrs_title_id> <title> <year>

Batch (the curation run's path):
    fetch_trailer.py --batch picks.json
where picks.json is a JSON array of objects:
    {"kind": "movie"|"show", "tmdb_id": 123, "title": "...", "year": 2026}
plus optional "holyarrs_id" and "poster_url" when the caller has them.

Source preference (feature-detected at runtime):
  * When the HolyArrs build exposes the MCP `trailers` tool (fork builds;
    stock HolyArrs 1.3.13 does not), the batch is sent to it in chunks of
    40 {kind, tmdb_id} and each found title's trailer is downloaded from
    its signed `mp4_url` — same naming and manifest mapping as the stock
    path (trailer file -> TMDB id in the manifest). A title with no
    `mp4_url`, a per-item error, or a failed download falls back to the
    yt-dlp path for that title only.
  * When the tool is absent (or the probe/call fails), every title takes
    the stock path: HolyArrs REST title detail (which carries the picked
    trailer's YouTube id) + yt-dlp at progressive <=720p. A failed or
    teaser-only fetch is skipped and logged; it never fails the batch.

Prints one JSON result line per title:
  {"ok": true, "file": "...", "poster": "...", "youtube_key": "...",
   "source": "mcp"|"ytdlp", "tmdb_id": ...}
  {"ok": false, "reason": "no-trailer" | "teaser-only" | "fetch-failed", ...}

Exit code is 0 whenever the outcome is a *known* outcome (including a
clean skip); non-zero means the run itself broke (bad args, bad batch
file, or HolyArrs unreachable in single-title mode). The curator treats
ok:false as skip-and-log, never as batch failure.
"""
import importlib.util
import json
import os
import re
import subprocess
import sys
import urllib.request

HOLYARRS = os.environ.get("HOLYARRS_URL", "http://holyarrs:6262").rstrip("/")
API_KEY = os.environ.get("HOLYARRS_API_KEY", "")
LIBRARY = os.environ.get("TRAILER_LIBRARY_PATH", "/data/media/trailers")

BATCH_SIZE = 40  # the MCP trailers tool accepts 1-40 titles per call


def _load_mcp_helper():
    """Locate scripts/holyarrs_mcp.py (the shared MCP probe) and load it.

    The whole repository is baked into the agent image at AGENT_REPOSITORY
    (default /app), and this file lives at
    <repo>/pi/skills/media-curator/scripts/. Returns None when the helper
    is missing — which means "stock build": every title takes the
    yt-dlp path, exactly as before."""
    here = os.path.dirname(os.path.abspath(__file__))
    candidates = [
        os.path.join(here, "..", "..", "..", "..", "scripts", "holyarrs_mcp.py"),
        os.path.join(os.environ.get("AGENT_REPOSITORY", "/app"),
                     "scripts", "holyarrs_mcp.py"),
    ]
    for path in candidates:
        path = os.path.abspath(path)
        if os.path.isfile(path):
            try:
                spec = importlib.util.spec_from_file_location("holyarrs_mcp", path)
                module = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(module)
                return module
            except Exception:
                return None
    return None


MCP = _load_mcp_helper()  # module or None; tests may replace this


def mcp_has(name):
    return bool(MCP) and MCP.has_tool(name)


def holyarrs_get(path):
    req = urllib.request.Request(HOLYARRS + path, headers={"X-Api-Key": API_KEY})
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read().decode())


def slug(text):
    return re.sub(r"[^A-Za-z0-9]+", "-", text).strip("-")[:80]


def download_file(url, target, timeout=300):
    req = urllib.request.Request(url, headers={"User-Agent": "media-agent/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as resp, open(target, "wb") as fh:
        fh.write(resp.read())


def target_for(title, year):
    stem = f"{slug(title)}-{year}"
    return os.path.join(LIBRARY, stem + ".mp4"), os.path.join(LIBRARY, stem + ".jpg")


def fetch_poster(entry, detail, poster_path):
    """Best-effort poster download; a missing poster is cosmetic."""
    poster_url = entry.get("poster_url") or (detail or {}).get("poster_url") \
        or (detail or {}).get("posterUrl") or ""
    if poster_url and not os.path.exists(poster_path):
        try:
            download_file(poster_url, poster_path, timeout=30)
        except Exception:
            return ""
    return poster_path


def ytdlp_download(youtube_key, target):
    proc = subprocess.run(
        ["yt-dlp", "-f", "bv*[height<=720][ext=mp4]/b[height<=720]",
         "--no-playlist", "-o", target,
         f"https://www.youtube.com/watch?v={youtube_key}"],
        capture_output=True, text=True, timeout=300)
    if proc.returncode != 0 or not os.path.exists(target):
        raise RuntimeError((proc.stderr or "")[-300:] or "yt-dlp failed")


def fetch_one(title_id, title, year):
    """The stock path: REST title detail (picked trailer's YouTube id) +
    yt-dlp. Returns (result_dict, exit_code); exit_code is 1 only when
    HolyArrs itself is unreachable (the run broke), 0 for every known
    outcome including clean skips."""
    try:
        detail = holyarrs_get(f"/api/v1/titles/{title_id}")
    except Exception as exc:  # backend unreachable: the run itself broke
        return {"ok": False, "reason": "holyarrs-unreachable", "detail": str(exc)}, 1
    trailer = detail.get("trailer") or {}
    youtube_key = trailer.get("youtube_id") or trailer.get("youtubeId") or ""
    kind = (trailer.get("kind") or "").lower()
    if not youtube_key:
        return {"ok": False, "reason": "no-trailer"}, 0
    if kind and kind != "trailer":
        return {"ok": False, "reason": "teaser-only", "kind": kind}, 0
    os.makedirs(LIBRARY, exist_ok=True)
    target, poster = target_for(title, year)
    if not os.path.exists(target):
        try:
            ytdlp_download(youtube_key, target)
        except Exception as exc:
            return {"ok": False, "reason": "fetch-failed", "detail": str(exc)}, 0
    poster = fetch_poster({}, detail, poster)
    return {"ok": True, "file": target, "poster": poster or None,
            "youtube_key": youtube_key, "source": "ytdlp"}, 0


def _mcp_trailer_rows(resp):
    """Normalize the MCP trailers response to per-title rows, matched by
    TMDB id. The exact envelope is a fork detail, so parse defensively:
    a top-level list or a list under results/items/trailers (bare or
    inside the JSON-RPC result)."""
    data = resp
    if isinstance(data, dict):
        for holder in (data, data.get("result") if isinstance(data.get("result"), dict) else {}):
            for k in ("results", "items", "trailers"):
                if isinstance(holder.get(k), list):
                    data = holder[k]
                    break
            if isinstance(data, list):
                break
    if not isinstance(data, list):
        return []
    rows = []
    for item in data:
        if not isinstance(item, dict):
            continue
        rows.append({
            "tmdb_id": item.get("tmdb_id", item.get("tmdbId")),
            "found": bool(item.get("found", not item.get("error"))),
            "error": item.get("error"),
            "mp4_url": item.get("mp4_url"),
            "mp4_audio": item.get("mp4_audio"),
        })
    return rows


def fetch_from_mp4(entry, mp4_url):
    """MCP path: download the signed mp4_url into the library, same
    naming and manifest mapping as the stock path."""
    os.makedirs(LIBRARY, exist_ok=True)
    target, poster = target_for(entry["title"], entry.get("year"))
    if not os.path.exists(target):
        download_file(mp4_url, target)  # signed & short-lived: download now
    result = {"ok": True, "file": target, "poster": None, "source": "mcp",
              "tmdb_id": entry.get("tmdb_id")}
    if entry.get("holyarrs_id"):
        # One REST call for the poster (and the youtube key, so a later
        # re-run or the manifest can still name the source video).
        try:
            detail = holyarrs_get(f"/api/v1/titles/{entry['holyarrs_id']}")
            trailer = detail.get("trailer") or {}
            result["youtube_key"] = trailer.get("youtube_id") \
                or trailer.get("youtubeId") or ""
            p = fetch_poster(entry, detail, poster)
            result["poster"] = p or None
        except Exception:
            pass  # poster is cosmetic; the trailer is the item
    else:
        p = fetch_poster(entry, None, poster)
        result["poster"] = p or None
    return result


def fallback_for(entry, why):
    """Per-title fallback to the stock yt-dlp path (needs a holyarrs_id
    to resolve the picked trailer's YouTube id)."""
    if not entry.get("holyarrs_id"):
        return {"ok": False, "reason": "no-trailer", "detail": why,
                "tmdb_id": entry.get("tmdb_id")}
    result, _code = fetch_one(entry["holyarrs_id"], entry["title"],
                              entry.get("year"))
    result["tmdb_id"] = entry.get("tmdb_id")
    return result


def run_batch(path):
    try:
        with open(path) as fh:
            entries = json.load(fh)
    except Exception:
        print(json.dumps({"ok": False, "reason": "bad-batch-file"}))
        return 2
    if not isinstance(entries, list) or not entries:
        print(json.dumps({"ok": False, "reason": "bad-batch-file"}))
        return 2
    entries = [e for e in entries if isinstance(e, dict) and e.get("tmdb_id") is not None]

    use_mcp = mcp_has("trailers")
    rows_by_id = {}
    if use_mcp:
        try:
            for i in range(0, len(entries), BATCH_SIZE):
                chunk = entries[i:i + BATCH_SIZE]
                resp = MCP.mcp_call("trailers", {
                    "titles": [{"kind": e.get("kind") or "movie",
                                "tmdb_id": e["tmdb_id"]} for e in chunk]})
                for row in _mcp_trailer_rows(resp):
                    if row["tmdb_id"] is not None:
                        rows_by_id[str(row["tmdb_id"])] = row
        except Exception:
            use_mcp = False  # probe said present, call failed: stock path

    for entry in entries:
        if use_mcp:
            row = rows_by_id.get(str(entry["tmdb_id"]))
            # A progressive mp4 without audio (mp4_audio false) would land
            # in Jellyfin silent; treat it as no usable mp4.
            if row and row.get("mp4_url") and row.get("mp4_audio") is not False:
                try:
                    result = fetch_from_mp4(entry, row["mp4_url"])
                except Exception:
                    result = fallback_for(entry, "mp4_url download failed")
            else:
                why = (row or {}).get("error") or (
                    "mp4 has no audio" if row and row.get("mp4_url")
                    else "no mp4_url")
                result = fallback_for(entry, why)
        else:
            result = fallback_for(entry, "mcp trailers tool absent")
        print(json.dumps(result))
    return 0


def main():
    args = sys.argv[1:]
    if args[:1] == ["--batch"]:
        if len(args) != 2:
            print(json.dumps({"ok": False, "reason": "bad-args"}))
            return 2
        return run_batch(args[1])
    if len(args) != 3:
        print(json.dumps({"ok": False, "reason": "bad-args"}))
        return 2
    result, code = fetch_one(args[0], args[1], args[2])
    print(json.dumps(result))
    return code


if __name__ == "__main__":
    sys.exit(main())