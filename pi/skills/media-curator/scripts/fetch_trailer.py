#!/usr/bin/env python3
"""Fetch one title's trailer into the Fresh Trailers library.

Usage: fetch_trailer.py <holyarrs_title_id> <title> <year>

Asks HolyArrs' REST API for the title (which carries its picked trailer),
downloads the trailer video with yt-dlp at progressive <=720p (single file,
no ffmpeg merge needed), and prints a JSON result line:
  {"ok": true, "file": "...", "poster": "...", "youtube_key": "..."}
  {"ok": false, "reason": "no-trailer" | "teaser-only" | "fetch-failed", ...}

Exit code is 0 whenever the outcome is a *known* outcome (including a clean
skip); non-zero means the run itself broke (bad args, HolyArrs unreachable).
The curator treats ok:false as skip-and-log, never as batch failure.
"""
import json
import os
import re
import subprocess
import sys
import urllib.request

HOLYARRS = os.environ.get("HOLYARRS_URL", "http://holyarrs:6262").rstrip("/")
API_KEY = os.environ.get("HOLYARRS_API_KEY", "")
LIBRARY = os.environ.get("TRAILER_LIBRARY_PATH", "/data/media/trailers")


def holyarrs_get(path):
    req = urllib.request.Request(HOLYARRS + path, headers={"X-Api-Key": API_KEY})
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read().decode())


def slug(text):
    return re.sub(r"[^A-Za-z0-9]+", "-", text).strip("-")[:80]


def main():
    if len(sys.argv) != 4:
        print(json.dumps({"ok": False, "reason": "bad-args"}))
        return 2
    title_id, title, year = sys.argv[1], sys.argv[2], sys.argv[3]
    try:
        detail = holyarrs_get(f"/api/v1/titles/{title_id}")
    except Exception as exc:  # backend unreachable: the run itself broke
        print(json.dumps({"ok": False, "reason": "holyarrs-unreachable", "detail": str(exc)}))
        return 1
    trailer = detail.get("trailer") or {}
    youtube_key = trailer.get("youtube_id") or trailer.get("youtubeId") or ""
    kind = (trailer.get("kind") or "").lower()
    if not youtube_key:
        print(json.dumps({"ok": False, "reason": "no-trailer"}))
        return 0
    if kind and kind != "trailer":
        print(json.dumps({"ok": False, "reason": "teaser-only", "kind": kind}))
        return 0
    os.makedirs(LIBRARY, exist_ok=True)
    stem = f"{slug(title)}-{year}"
    target = os.path.join(LIBRARY, stem + ".mp4")
    if not os.path.exists(target):
        proc = subprocess.run(
            ["yt-dlp", "-f", "bv*[height<=720][ext=mp4]/b[height<=720]",
             "--no-playlist", "-o", target,
             f"https://www.youtube.com/watch?v={youtube_key}"],
            capture_output=True, text=True, timeout=300)
        if proc.returncode != 0 or not os.path.exists(target):
            print(json.dumps({"ok": False, "reason": "fetch-failed",
                              "detail": (proc.stderr or "")[-300:]}))
            return 0
    poster = os.path.join(LIBRARY, stem + ".jpg")
    poster_url = detail.get("poster_url") or detail.get("posterUrl") or ""
    if poster_url and not os.path.exists(poster):
        try:
            req = urllib.request.Request(poster_url, headers={"User-Agent": "media-agent/1.0"})
            with urllib.request.urlopen(req, timeout=30) as resp, open(poster, "wb") as fh:
                fh.write(resp.read())
        except Exception:
            poster = ""  # a missing poster is cosmetic; the trailer is the item
    print(json.dumps({"ok": True, "file": target, "poster": poster or None,
                      "youtube_key": youtube_key}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
