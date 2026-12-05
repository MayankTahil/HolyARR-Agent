#!/usr/bin/env python3
"""Instantiation check for the media-agent stack.

Run on the Docker host after `./agent init` and `./agent up`:
    python3 scripts/media_check.py [--env .env]

Verifies, in order, the prerequisites an instantiating user must supply and
the backend services that must be running:

  1. .env inputs are present (model backend, HolyArrs keys, TMDB token,
     Jellyfin key/user, generated internal tokens).
  2. The media tree exists with the subfolders every service expects.
  3. HolyArrs answers on its REST API with the configured API key.
  4. The HolyArrs MCP endpoint completes an initialize + tools/list
     handshake with the configured AI key and exposes the expected tools.
     The fork-added surfaces (trailers, needs_decision, decide) are
     reported as informational present/absent lines only — absence is the
     stock state, never a failure.
  5. Jellyfin answers, the API key authenticates, the configured user
     exists, and a "Fresh Trailers" library is present.
  6. The agent API itself is healthy.

Exit code 0 = every required check passed (warnings allowed). Nothing here
mutates any service; all calls are reads or protocol handshakes.
"""
import json
import os
import sys
import urllib.request
import urllib.error

try:
    import holyarrs_mcp  # shared MCP probe (scripts/ is sys.path[0] when run as a script)
except ImportError:
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import holyarrs_mcp

EXPECTED_MCP_TOOLS = {"search_titles", "library_lookup", "calendar",
                      "downloads", "my_asks", "health", "ask_for_title"}

results = []


def report(ok, label, detail="", warn=False):
    mark = "WARN" if warn and ok else ("PASS" if ok else "FAIL")
    results.append((mark, label, detail))
    print(f"[{mark}] {label}" + (f" — {detail}" if detail else ""))


def report_new_tools(tools):
    """Fork-added MCP surfaces (trailers, needs_decision, decide).
    Informational only: stock HolyArrs 1.3.13 lacks them and the agent's
    stock paths cover their absence, so absence is never a failure."""
    for name in holyarrs_mcp.NEW_TOOLS:
        report(True, f"HolyArrs MCP '{name}' tool",
               "present — the agent prefers the MCP surface"
               if name in tools
               else "absent (stock HolyArrs) — REST/yt-dlp fallback in use")


def load_env(path):
    env = {}
    if not os.path.exists(path):
        return env
    for line in open(path):
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            env[key.strip()] = value.strip()
    return env


def http(method, url, headers=None, body=None, timeout=10):
    req = urllib.request.Request(url, method=method, headers=headers or {},
                                 data=json.dumps(body).encode() if body is not None else None)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode()
            return resp.status, json.loads(raw) if raw else {}
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode()
        try:
            return exc.code, json.loads(raw) if raw else {}
        except json.JSONDecodeError:
            return exc.code, {"raw": raw[:200]}
    except Exception as exc:
        return None, {"error": str(exc)}


def main():
    env_path = ".env"
    if "--env" in sys.argv:
        env_path = sys.argv[sys.argv.index("--env") + 1]
    env = load_env(env_path)
    get = lambda k, d="": env.get(k) or os.environ.get(k) or d

    # 1. Inputs -------------------------------------------------------------
    if not env:
        report(False, ".env present", f"{env_path} not found — copy .env.example to .env and fill it in")
        return finish()
    for key in ("LLM_BASE_URL", "LLM_MODEL"):
        report(bool(get(key)), f".env {key} set")
    for key in ("AGENT_API_TOKEN", "MEMORY_TOKEN"):
        report(len(get(key)) >= 24, f".env {key} generated", "run ./agent init" if len(get(key)) < 24 else "")
    for key in ("HOLYARRS_MCP_KEY", "HOLYARRS_API_KEY", "JELLYFIN_API_KEY", "JELLYFIN_USER_ID"):
        report(bool(get(key)), f".env {key} set",
               "see the HolyArrs/Jellyfin section of .env.example" if not get(key) else "")
    if get("HOLYARRS_METADATA_MODE", "own") == "own":
        report(bool(get("TMDB_READ_TOKEN")), ".env TMDB_READ_TOKEN set (own-keys metadata mode)")
    if get("HOLYARRS_API_KEY_FILE"):
        # Headless bootstrap is wired: HolyArrs reconciles this key file
        # at every start and refuses to start if the key was deleted
        # inside HolyArrs while the file still holds it.
        report(os.path.isfile(".secrets/holyarrs_api_key"),
               ".secrets/holyarrs_api_key present (headless bootstrap)",
               "" if os.path.isfile(".secrets/holyarrs_api_key") else
               "HOLYARRS_API_KEY_FILE is set but the host file is missing — HolyArrs will refuse to start")
    scopes = get("HOLYARRS_API_KEY_SCOPES")
    if scopes:
        # API key scopes are HolyArrs' coarse set; the fine-grained names
        # (library.read, downloads.decisions.change, ...) are plugin
        # permissions and HolyArrs refuses to start if they appear here.
        held = {s.strip() for s in scopes.split(",") if s.strip()}
        covered = {"read", "write"} <= held or "all" in held
        report(covered, "HOLYARRS_API_KEY_SCOPES includes read+write",
               "" if covered else
               f"holds {sorted(held)} — the agent needs read (GET routes) and write (asks, decisions); fine-grained plugin permission names are rejected by HolyArrs at start")
        extra = held & {"admin", "control", "all"}
        if extra:
            report(True, "HOLYARRS_API_KEY_SCOPES least privilege",
                   f"{sorted(extra)} granted beyond the agent's needs (people/keys/restarts) — narrow to read,write",
                   warn=True)

    # 2. Media tree -----------------------------------------------------------
    media_root = get("MEDIA_HOST_ROOT", "./media-data")
    for sub in ("movies", "tv", "music", "downloads", "trailers"):
        report(os.path.isdir(os.path.join(media_root, sub)), f"media tree {media_root}/{sub}/ exists")

    holyarrs_port = get("HOLYARRS_PORT", "6262")
    jellyfin_port = get("JELLYFIN_PORT", "8096")
    holyarrs = f"http://127.0.0.1:{holyarrs_port}"
    jellyfin = f"http://127.0.0.1:{jellyfin_port}"

    # 3. HolyArrs REST --------------------------------------------------------
    status, body = http("GET", holyarrs + "/api/v1/health", {"X-Api-Key": get("HOLYARRS_API_KEY")})
    report(status == 200, "HolyArrs REST /api/v1/health with API key",
           "" if status == 200 else f"got {status}: {body if status else 'unreachable — is the stack up?'}")
    # Version drift vs the compose pin (docs/upgrade.md). /health may not
    # expose a version; then say so instead of guessing.
    PIN_MINOR = (1, 3)  # holyarrs/holyarrs:1.3.13 in compose.yaml
    ver = None
    if isinstance(body, dict):
        for k in ("version", "Version", "app_version", "appVersion"):
            if isinstance(body.get(k), str):
                ver = body[k]
                break
    if ver:
        try:
            parts = tuple(int(x) for x in ver.strip().lstrip("v").split(".")[:2])
            drift = (parts[0] - PIN_MINOR[0]) * 100 + (parts[1] - PIN_MINOR[1])
            if drift >= 2:
                report(True, f"HolyArrs version {ver} vs pin 1.3.x",
                       "more than a minor version ahead of the pin — re-baseline per docs/upgrade.md", warn=True)
            elif drift == 1:
                report(True, f"HolyArrs version {ver} vs pin 1.3.x",
                       "one minor version ahead of the pin; review before the next bump")
            else:
                report(True, f"HolyArrs version {ver} vs pin 1.3.x")
        except ValueError:
            report(True, "HolyArrs version check", f"unparsable version {ver!r}; compare manually", warn=True)
    elif status == 200:
        report(True, "HolyArrs version check",
               "/health exposes no version; compare manually against the compose pin", warn=True)

    # 4. HolyArrs MCP handshake -------------------------------------------------
    status, body = http("POST", holyarrs + "/api/v1/mcp",
                        {"Authorization": "Bearer " + get("HOLYARRS_MCP_KEY"),
                         "Content-Type": "application/json",
                         "Accept": "application/json, text/event-stream"},
                        {"jsonrpc": "2.0", "id": 1, "method": "initialize",
                         "params": {"protocolVersion": "2025-03-26", "capabilities": {},
                                    "clientInfo": {"name": "media-check", "version": "1.0"}}})
    mcp_ok = status == 200 and "result" in body
    report(mcp_ok, "HolyArrs MCP initialize with AI key",
           "" if mcp_ok else f"got {status} — check HOLYARRS_FLAGS includes ai_apps, 'Let AI apps connect' is on, and the key is an AI key")
    if mcp_ok:
        status, body = http("POST", holyarrs + "/api/v1/mcp",
                            {"Authorization": "Bearer " + get("HOLYARRS_MCP_KEY"),
                             "Content-Type": "application/json",
                             "Accept": "application/json, text/event-stream"},
                            {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}})
        tools = {t.get("name") for t in body.get("result", {}).get("tools", [])}
        missing = EXPECTED_MCP_TOOLS - tools
        # The fork-added surfaces (holyarrs_mcp.NEW_TOOLS) are reported
        # separately below as informational lines; they are not "extras to
        # review".
        extras = tools - EXPECTED_MCP_TOOLS - set(holyarrs_mcp.NEW_TOOLS)
        if missing:
            report(False, "HolyArrs MCP tool set covers this agent's expectations",
                   f"missing {sorted(missing)} (got {sorted(tools)}) — a HolyArrs version change; review before relying on it")
        elif extras:
            # Since HolyArrs 1.3, installed plugins can expose their own MCP
            # tools (plugin.*), so the list may legitimately exceed the seven
            # built-ins. Extras are reported, not failed.
            report(True, "HolyArrs MCP tool set covers this agent's expectations",
                   f"extra tools beyond the expected seven: {sorted(extras)} — plugin-provided tools (plugin.*) are normal; review anything else",
                   warn=True)
        else:
            report(True, "HolyArrs MCP tool set matches this agent's expectations")
        report_new_tools(tools)

    # 5. Jellyfin ---------------------------------------------------------------
    status, body = http("GET", jellyfin + "/System/Info/Public")
    report(status == 200, "Jellyfin /System/Info/Public",
           f"version {body.get('Version')}" if status == 200 else f"got {status} — is the stack up?")
    if status == 200:
        jf = {"X-Emby-Token": get("JELLYFIN_API_KEY")}
        status, body = http("GET", jellyfin + f"/Users/{get('JELLYFIN_USER_ID')}", jf)
        report(status == 200, "Jellyfin API key authenticates and user exists",
               "" if status == 200 else f"got {status}")
        status, body = http("GET", jellyfin + "/Library/MediaFolders", jf)
        names = [i.get("Name") for i in body.get("Items", [])] if status == 200 else []
        report("Fresh Trailers" in names, "Jellyfin 'Fresh Trailers' library exists",
               "" if "Fresh Trailers" in names else f"libraries found: {names} — create it (home-videos type, folder /data/media/trailers)")

    # 6. Agent API ----------------------------------------------------------------
    status, body = http("GET", f"http://127.0.0.1:{get('AGENT_PORT', '8787')}/healthz")
    report(status == 200, "Agent API /healthz", "" if status == 200 else f"got {status}")

    return finish()


def finish():
    failed = [r for r in results if r[0] == "FAIL"]
    print()
    print(f"{len(results) - len(failed)}/{len(results)} checks passed" +
          (f"; {len(failed)} FAILED" if failed else ""))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
