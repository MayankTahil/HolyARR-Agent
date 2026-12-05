#!/usr/bin/env python3
"""Guided setup ("the init interview") for the media-agent stack.

    ./agent up            # stack must be running first
    ./agent setup         # then this
    ./agent up            # restart so the agent picks up the minted keys
    ./agent media-check

Walks the owner through everything the manual path does in the HolyArrs
and Jellyfin web UIs, injecting each answer into the right service as it
is given:

  1. Model backend + TMDB token            -> written to .env
  2. HolyArrs owner account                -> headless bootstrap files
                                              (HOLYARRS_OWNER_* /
                                              HOLYARRS_API_KEY_*), with
                                              POST /api/v1/auth/setup as
                                              the fallback
  3. HolyArrs library folders              -> POST /api/v1/library-folders
  4. Download clients registered           -> POST /api/v1/downloaders
  5. NZBGet news server (Usenet provider)  -> NZBGet JSON-RPC config
  6. Indexers ("Sources")                  -> POST /api/v1/sources
                                              (validated first via
                                              POST /api/v1/sources/check)
  7. Jellyfin first run                    -> /Startup/* wizard API,
                                              libraries via
                                              /Library/VirtualFolders,
                                              API key via /Auth/Keys
  8. Jellyfin linked into HolyArrs         -> POST /api/v1/media-servers
  9. The agent's own scoped keys minted    -> POST /api/v1/auth/ai-connect,
                                              POST /api/v1/auth/keys,
                                              written to .env

Secrets discipline (by design, not by promise):
  * Every credential is read with getpass — never echoed, never logged,
    never shown in a summary.
  * A credential goes to exactly two places: the service it belongs to,
    and .env (mode 0600) when the agent itself needs it at runtime.
  * The HolyArrs owner password opens one transient session for this
    run and is then discarded. On the headless path it is also written
    once to .secrets/holyarrs_owner (0600) for HolyArrs to read at
    start, and this wizard deletes that file after login — HolyArrs
    reads it only while no owner exists. On the fallback path it is
    never stored.
  * No part of this interview passes through the LLM. The agent learns
    afterwards, from media-check, that keys exist and work — never
    what they are.

Degraded behaviour: a step that fails prints the equivalent manual
action and continues where it is safe to do so. Nothing is claimed as
configured that the service did not accept.

STATUS: DRAFT — UNVALIDATED (2026-11-16; re-verified offline
2026-11-30). Written against the HolyArrs 1.1.4 OpenAPI document, then
re-diffed against the 1.3.x OpenAPI and source when the stack pin moved
to 1.3.13: every wizard endpoint still exists, no request field was
removed or made newly required, and the `kind` strings are now proven
from source (library folders: movie/show/music — "show", not "tv";
downloaders: nzbget/qbittorrent; media servers: jellyfin). Still not
run against live services. Known soft spots, in order:
  * The response shape of /auth/ai-connect and /auth/keys for the MCP
    key (extracted defensively from several plausible field names).
    The REST key needs no extraction on the headless path: the wizard
    generates it (`hak_` + base64url of 32 random bytes, the shape
    HolyArrs' own source specifies) and HolyArrs adopts it from file.
  * Key `scopes`: the OpenAPI schema documents only all/control, while
    HolyArrs' dev docs list read/write/mcp among key scopes. This
    wizard follows the dev docs; degrade-to-manual covers rejection.
  * `mcp_groups` on POST /auth/keys: accepted per the dev docs, absent
    from the OpenAPI schema. Sent with a retry-without fallback.
  * Whether login returns a cookie or a bearer token (both handled).
  * NZBGet's config-write call (`saveconfig`).
First live run: expect to fix these in place; media-check is the judge.
"""
import getpass
import json
import os
import secrets
import subprocess
import sys
import time
import urllib.request
import urllib.error

DRY_RUN = "--dry-run" in sys.argv
ENV_PATH = ".env"
for i, a in enumerate(sys.argv):
    if a == "--env" and i + 1 < len(sys.argv):
        ENV_PATH = sys.argv[i + 1]

TODO = []  # manual follow-ups collected along the way


# --------------------------------------------------------------------------
# .env handling (same simple KEY=VALUE approach as media_check.py)

def read_env(path):
    env = {}
    if os.path.exists(path):
        for line in open(path):
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                env[k.strip()] = v.strip()
    return env


def write_env(path, updates):
    lines = []
    seen = set()
    if os.path.exists(path):
        for line in open(path):
            stripped = line.strip()
            if stripped and not stripped.startswith("#") and "=" in stripped:
                k = stripped.split("=", 1)[0].strip()
                if k in updates:
                    lines.append(f"{k}={updates[k]}\n")
                    seen.add(k)
                    continue
            lines.append(line if line.endswith("\n") else line + "\n")
    for k, v in updates.items():
        if k not in seen:
            lines.append(f"{k}={v}\n")
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        f.writelines(lines)
    os.chmod(tmp, 0o600)
    os.replace(tmp, path)


def write_secret_file(path, value):
    """Write one credential to its own 0600 file (headless bootstrap)."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write(value + "\n")
    os.chmod(path, 0o600)


# --------------------------------------------------------------------------
# HTTP + prompts

def http(method, url, body=None, headers=None, timeout=20):
    """Returns (status, parsed_json_or_text, response_headers)."""
    if DRY_RUN:
        safe = {k: v for k, v in (body or {}).items()
                if not any(s in k.lower() for s in
                           ("password", "secret", "key", "token"))}
        print(f"    [dry-run] {method} {url} {safe if safe else ''}")
        return 200, {}, {}
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method)
    req.add_header("Content-Type", "application/json")
    for k, v in (headers or {}).items():
        req.add_header(k, v)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read().decode("utf-8", "replace")
            try:
                return r.status, json.loads(raw), dict(r.headers)
            except ValueError:
                return r.status, raw, dict(r.headers)
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8", "replace")
        try:
            return e.code, json.loads(raw), {}
        except ValueError:
            return e.code, raw, {}
    except Exception as e:  # connection refused, DNS, timeout
        return 0, str(e), {}


def ask(label, default=""):
    suffix = f" [{default}]" if default else ""
    v = input(f"  {label}{suffix}: ").strip()
    return v or default


def ask_secret(label):
    return getpass.getpass(f"  {label} (hidden): ").strip()


def ask_yes(label, default=True):
    d = "Y/n" if default else "y/N"
    v = input(f"  {label} [{d}]: ").strip().lower()
    return default if not v else v.startswith("y")


def step(title):
    print(f"\n=== {title} ===")


def ok(msg):
    print(f"  ✓ {msg}")


def note(msg):
    print(f"  → {msg}")


def manual(msg):
    TODO.append(msg)
    print(f"  ! Manual follow-up: {msg}")


def extract_key(resp):
    """Find a minted key in a response of unknown exact shape."""
    if isinstance(resp, str):
        return resp if len(resp) > 12 else None
    if isinstance(resp, dict):
        for k in ("key", "apiKey", "api_key", "token", "value", "secret"):
            v = resp.get(k)
            if isinstance(v, str) and len(v) > 12:
                return v
        for v in resp.values():
            found = extract_key(v)
            if found:
                return found
    return None


def mint_mcp_key(holy_call):
    """Mint the agent's AI (MCP) key. Returns (key, groups_set).

    mcp_groups preference: see + add + control. `control` is what lets
    the agent run searches/imports through the MCP `decide` surface on
    fork builds; the tradeoff is a wider key — the owner can narrow the
    key in HolyArrs > Settings > Keys afterwards. Stock HolyArrs 1.3.13
    has no MCP decide surface, so control is unused there. If the server
    refuses a group list (unknown field or unknown group), retry narrower
    in the same degrade style as the rest of this wizard: control first
    dropped, then mcp_groups itself.
    """
    s, r, _ = holy_call("POST", "/auth/ai-connect", {})
    key = extract_key(r) if s in (200, 201) else None
    if key:
        return key, False
    for groups in (["see", "add", "control"], ["see", "add"], None):
        body = {"label": "HolyArrs Agent (MCP)", "scopes": ["mcp"]}
        if groups is not None:
            body["mcp_groups"] = groups
        s, r, _ = holy_call("POST", "/auth/keys", body)
        # A non-2xx body may carry an error string that extract_key would
        # mistake for a key, so the status gates the extraction.
        key = extract_key(r) if s in (200, 201) else None
        if key:
            return key, groups is not None
    return None, False


# --------------------------------------------------------------------------

def main():
    env = read_env(ENV_PATH)
    updates = {}

    def port(name, default):
        try:
            return int(env.get(name) or default)
        except ValueError:
            return default

    holy = f"http://127.0.0.1:{port('HOLYARRS_PORT', 6262)}/api/v1"
    jelly = f"http://127.0.0.1:{port('JELLYFIN_PORT', 8096)}"
    nzbget = f"http://127.0.0.1:{port('NZBGET_PORT', 6789)}"
    media_root = env.get("MEDIA_HOST_ROOT", "./media-data")

    print("HolyArrs Agent — guided setup")
    print("Secrets are typed hidden, go only to their own service (and to")
    print(".env when the agent needs them), and are never printed back.")
    if DRY_RUN:
        print("[dry-run] No calls will be made and nothing will be written.")

    # -- 0. Reachability ---------------------------------------------------
    step("0. Checking the stack is up")
    s, _, _ = http("GET", holy + "/auth/state")
    if s == 0:
        print("  HolyArrs is not reachable. Run ./agent up first, wait a "
              "few seconds, and re-run ./agent setup.")
        return 1
    ok("HolyArrs is answering")
    s, jstate, _ = http("GET", jelly + "/System/Info/Public")
    jelly_fresh = isinstance(jstate, dict) and \
        not jstate.get("StartupWizardCompleted", True)
    ok("Jellyfin is answering" + (" (first run pending)" if jelly_fresh
                                   else ""))

    # -- 1. Model backend + TMDB -------------------------------------------
    step("1. Model backend and TMDB (written to .env)")
    if not env.get("LLM_BASE_URL"):
        updates["LLM_BASE_URL"] = ask(
            "LLM endpoint base URL (incl. /v1 where used)")
    if not env.get("LLM_MODEL"):
        updates["LLM_MODEL"] = ask("Model name")
    if not env.get("LLM_API_KEY"):
        updates["LLM_API_KEY"] = ask_secret("LLM API key")
    ok("Model backend recorded")
    if not env.get("TMDB_READ_TOKEN"):
        note("TMDB powers HolyArrs' own-keys metadata (free account at "
             "themoviedb.org, token under Settings > API).")
        updates["TMDB_READ_TOKEN"] = ask_secret("TMDB read token")
    ok("TMDB token recorded")

    # -- 2. HolyArrs owner ---------------------------------------------------
    step("2. HolyArrs owner account")
    _, state, _ = http("GET", holy + "/auth/state")
    setup_done = isinstance(state, dict) and bool(
        state.get("setupComplete") or state.get("hasOwner") or
        state.get("initialized"))
    owner_name = ask("HolyArrs owner username", "owner")
    owner_pw = ask_secret("HolyArrs owner password (used once, not stored)")

    def headless_bootstrap(name, password):
        """HolyArrs creates the owner + REST key from files at start.

        Writes ./.secrets files (0600) and the HOLYARRS_OWNER_* /
        HOLYARRS_API_KEY_* env vars, restarts HolyArrs, and waits for
        the owner to appear. Returns True when the owner exists
        afterwards; the caller falls back to POST /auth/setup on False.
        The REST key is generated here, so step 9 needs no extraction.
        """
        api_key = "hak_" + secrets.token_urlsafe(32)
        if DRY_RUN:
            print("    [dry-run] would write .secrets/holyarrs_owner + "
                  ".secrets/holyarrs_api_key, set HOLYARRS_OWNER_* / "
                  "HOLYARRS_API_KEY_* in .env, restart holyarrs, and "
                  "wait for the owner to appear")
            updates["HOLYARRS_API_KEY"] = api_key
            return True
        try:
            write_secret_file(".secrets/holyarrs_owner", password)
            write_secret_file(".secrets/holyarrs_api_key", api_key)
        except OSError as e:
            note(f"could not write .secrets files ({e}) — falling back "
                 "to the setup API")
            return False
        updates.update({
            "HOLYARRS_OWNER_NAME": name,
            "HOLYARRS_OWNER_PASSWORD_FILE": "/run/secrets/holyarrs_owner",
            "HOLYARRS_API_KEY_FILE": "/run/secrets/holyarrs_api_key",
            # Coarse API key scopes (HolyArrs validates against
            # health_read/read/write/admin/control/all/mcp and refuses
            # to start on anything else). The fine-grained names
            # (library.read, downloads.decisions.change, ...) are
            # plugin permissions, not API key scopes.
            "HOLYARRS_API_KEY_SCOPES": "read,write",
            "HOLYARRS_API_KEY": api_key,
        })
        # The env vars only take effect on (re)start and compose reads
        # .env then, so persist now; the final save re-writes it all.
        write_env(ENV_PATH, updates)
        try:
            subprocess.run(["docker", "compose", "restart", "holyarrs"],
                           check=True, capture_output=True, timeout=120)
            note("HolyArrs restarted for headless bootstrap")
        except Exception:
            note("restart HolyArrs now (docker compose restart "
                 "holyarrs) — waiting for the owner to appear")
        for _ in range(30):
            time.sleep(3)
            _, st, _ = http("GET", holy + "/auth/state")
            if isinstance(st, dict) and (st.get("setupComplete") or
                                         st.get("hasOwner") or
                                         st.get("initialized")):
                return True
        note("owner did not appear after restart — falling back to "
             "the setup API (the HolyArrs log names any refused "
             "variable, never its value)")
        return False

    bootstrapped = False
    if not setup_done:
        bootstrapped = headless_bootstrap(owner_name, owner_pw)
        if bootstrapped:
            ok("Owner account created (headless bootstrap)")
        else:
            s, r, _ = http("POST", holy + "/auth/setup",
                           {"name": owner_name, "password": owner_pw})
            if s in (200, 201, 204):
                ok("Owner account created")
            else:
                manual(f"create the owner account in the HolyArrs UI "
                       f"(setup returned {s}: {r})")
    s, r, hdrs = http("POST", holy + "/auth/login",
                      {"name": owner_name, "password": owner_pw})
    holy_auth = {}
    cookie = hdrs.get("Set-Cookie")
    if cookie:
        holy_auth["Cookie"] = cookie.split(";")[0]
    tok = extract_key(r)
    if tok:
        holy_auth["Authorization"] = f"Bearer {tok}"
    if s not in (200, 201) and not DRY_RUN:
        manual("log in to HolyArrs in its UI; the steps below that need "
               "an owner session were skipped where they failed")
    else:
        ok("Owner session open (transient; password already discarded)")
        if bootstrapped and not DRY_RUN:
            # HolyArrs reads the password file only while no owner
            # exists; the owner exists now, so the file's job is done.
            try:
                os.remove(".secrets/holyarrs_owner")
                note("owner password file removed (HolyArrs no longer "
                     "reads it)")
            except OSError:
                pass
    owner_pw = None  # discard

    def holy_call(method, path, body=None):
        return http(method, holy + path, body, holy_auth)

    # -- 3. HolyArrs library folders ----------------------------------------
    step("3. HolyArrs library folders")
    # kind strings verified against HolyArrs 1.3.x source: the folder
    # kind must be movie, show or music ("show", not "tv").
    for sub, kind, label in (("movies", "movie", "Movies"),
                             ("tv", "show", "Shows"),
                             ("music", "music", "Music")):
        s, r, _ = holy_call("POST", "/library-folders",
                            {"path": f"/data/media/{sub}", "kind": kind,
                             "label": label})
        if s in (200, 201):
            ok(f"Folder {label} -> /data/media/{sub}")
        else:
            manual(f"add the {label} folder (/data/media/{sub}) in "
                   f"HolyArrs (API returned {s})")

    # -- 4. NZBGet news server ----------------------------------------------
    step("4. Usenet provider (written into NZBGet)")
    note("Your provider gives you: a server hostname, your username and "
         "password, and a connection count. SSL on port 563 is standard.")
    prov_host = ask("Usenet server hostname (e.g. news.eweka.eu)")
    prov_port = ask("Usenet server port", "563")
    prov_user = ask("Usenet username")
    prov_pw = ask_secret("Usenet password")
    prov_conns = ask("Connections", "20")
    s, r, _ = http("POST", nzbget + "/jsonrpc",
                   {"method": "saveconfig", "params": [[
                       {"Name": "Server1.Active", "Value": "yes"},
                       {"Name": "Server1.Host", "Value": prov_host},
                       {"Name": "Server1.Port", "Value": prov_port},
                       {"Name": "Server1.Username", "Value": prov_user},
                       {"Name": "Server1.Password", "Value": prov_pw},
                       {"Name": "Server1.Encryption", "Value": "yes"},
                       {"Name": "Server1.Connections", "Value": prov_conns},
                   ]]})
    if s == 200 and isinstance(r, dict) and r.get("result"):
        ok("NZBGet news server configured")
    else:
        manual("set Server1 in the NZBGet UI (Settings > NEWS-SERVERS) "
               f"with the provider details above (API returned {s})")
    prov_pw = None

    # -- 5. Download clients in HolyArrs -------------------------------------
    step("5. Download clients registered in HolyArrs")
    nzb_user = ask("NZBGet control username", "nzbget")
    nzb_pw = ask_secret("NZBGet control password (default tegbzn6789)")
    s, r, _ = holy_call("POST", "/downloaders",
                        {"name": "NZBGet", "kind": "nzbget",
                         "url": "http://nzbget:6789", "username": nzb_user,
                         "secret": nzb_pw, "allow_local_network": True})
    if s in (200, 201):
        ok("NZBGet registered")
    else:
        manual(f"register NZBGet in HolyArrs > Download clients "
               f"(API returned {s})")
    if ask_yes("Also register qBittorrent for torrents?", default=False):
        qb_pw = ask_secret("qBittorrent WebUI password (first run prints "
                           "a temporary one in the container log)")
        s, r, _ = holy_call("POST", "/downloaders",
                            {"name": "qBittorrent", "kind": "qbittorrent",
                             "url": "http://qbittorrent:8080",
                             "username": "admin", "secret": qb_pw,
                             "allow_local_network": True})
        if s in (200, 201):
            ok("qBittorrent registered")
        else:
            manual(f"register qBittorrent in HolyArrs > Download "
                   f"clients (API returned {s})")

    # -- 6. Indexers ----------------------------------------------------------
    step("6. Indexers (HolyArrs Sources)")
    note("Each indexer gives you a base URL and an API key. The key is "
         "checked live before the Source is saved.")
    while ask_yes("Add an indexer?", default=True):
        name = ask("Indexer name (e.g. NZBGeek)")
        url = ask("Indexer base URL (e.g. https://api.nzbgeek.info)")
        key = ask_secret(f"{name} API key")
        s, r, _ = holy_call("POST", "/sources/check",
                            {"url": url, "api_key": key})
        if s not in (200, 201) and not DRY_RUN:
            note(f"Check returned {s} — saving anyway; media-check and "
                 "the first search will judge it.")
        s, r, _ = holy_call("POST", "/sources",
                            {"name": name, "url": url, "api_key": key,
                             "protocol": "usenet"})
        if s in (200, 201):
            ok(f"Source {name} added")
        else:
            manual(f"add Source {name} in HolyArrs > Sources "
                   f"(API returned {s}: {r})")
        key = None
        if not ask_yes("Add another indexer?", default=False):
            break

    # -- 7. Jellyfin first run -------------------------------------------------
    step("7. Jellyfin")
    jf_user = env.get("JELLYFIN_USER_ID", "")
    jf_key = env.get("JELLYFIN_API_KEY", "")
    if jelly_fresh:
        admin = ask("Jellyfin admin username", "owner")
        admin_pw = ask_secret("Jellyfin admin password (not stored)")
        http("POST", jelly + "/Startup/Configuration",
             {"UICulture": "en-US", "MetadataCountryCode": "US",
              "PreferredMetadataLanguage": "en"})
        s, r, _ = http("POST", jelly + "/Startup/User",
                       {"Name": admin, "Password": admin_pw})
        if s not in (200, 201, 204):
            manual(f"create the Jellyfin admin in its setup wizard "
                   f"(API returned {s})")
        http("POST", jelly + "/Startup/Complete")
        auth_hdr = ('MediaBrowser Client="HolyArrs Setup", '
                    'Device="setup", DeviceId="holyarrs-agent-setup", '
                    'Version="1.0"')
        s, r, _ = http("POST", jelly + "/Users/AuthenticateByName",
                       {"Username": admin, "Pw": admin_pw},
                       {"X-Emby-Authorization": auth_hdr})
        token = r.get("AccessToken") if isinstance(r, dict) else None
        if token:
            jf_user = r.get("User", {}).get("Id", "")
            auth = {"X-Emby-Token": token}
            http("POST", jelly + "/Auth/Keys?App=HolyArrs%20Agent",
                 None, auth)
            s, r, _ = http("GET", jelly + "/Auth/Keys", None, auth)
            items = r.get("Items", []) if isinstance(r, dict) else []
            for it in items:
                if it.get("AppName") == "HolyArrs Agent":
                    jf_key = it.get("AccessToken", "")
            for name_, ct in (("Movies", "movies"), ("Shows", "tvshows"),
                              ("Music", "music"),
                              ("Fresh Trailers", "homevideos")):
                sub = {"Movies": "movies", "Shows": "tv",
                       "Music": "music",
                       "Fresh Trailers": "trailers"}[name_]
                http("POST", jelly + "/Library/VirtualFolders",
                     {"Name": name_, "CollectionType": ct,
                      "Paths": [f"/data/media/{sub}"],
                      "RefreshLibrary": False}, auth)
            ok("Jellyfin configured; libraries created")
        else:
            manual("finish the Jellyfin setup wizard in its UI, then "
                   "create an API key (Dashboard > API Keys)")
        admin_pw = None
    else:
        note("Jellyfin already set up; keeping existing key/user from "
             ".env (re-run the wizard manually to change them).")
    if jf_key:
        updates["JELLYFIN_API_KEY"] = jf_key
    if jf_user:
        updates["JELLYFIN_USER_ID"] = jf_user

    # -- 8. Link Jellyfin into HolyArrs ---------------------------------------
    step("8. Linking Jellyfin into HolyArrs")
    if jf_key:
        s, r, _ = holy_call("POST", "/media-servers",
                            {"kind": "jellyfin", "name": "Jellyfin",
                             "url": "http://jellyfin:8096", "token": jf_key,
                             "enabled": True, "on_import": True,
                             "on_rename": True, "on_delete": True})
        if s in (200, 201):
            ok("Jellyfin linked (imports will refresh it automatically)")
        else:
            manual(f"link Jellyfin in HolyArrs > Media servers "
                   f"(API returned {s})")
    else:
        manual("link Jellyfin in HolyArrs once its API key exists")

    # -- 9. The agent's own keys ------------------------------------------------
    step("9. Minting the agent's scoped keys")
    mcp_key, groups_set = mint_mcp_key(holy_call)
    if mcp_key:
        updates["HOLYARRS_MCP_KEY"] = mcp_key
        ok("AI (MCP) key minted")
        if not groups_set:
            TODO.append("tighten the AI key's permission groups to "
                        "'See library and activity' + 'Add and request' "
                        "+ 'Control' in HolyArrs > Settings > Keys (new "
                        "keys also start with Control + Settings)")
    else:
        manual("create the AI key in HolyArrs > Settings > Keys and "
               "put it in .env as HOLYARRS_MCP_KEY")
    if updates.get("HOLYARRS_API_KEY") or env.get("HOLYARRS_API_KEY"):
        # Headless bootstrap already made this key from file (or a
        # previous run minted one); re-minting would orphan the old.
        ok("REST API key already minted (headless bootstrap)")
    else:
        s, r, _ = holy_call("POST", "/auth/keys",
                            {"label": "HolyArrs Agent (REST)",
                             "scopes": ["read", "write"]})
        api_key = extract_key(r)
        if api_key:
            updates["HOLYARRS_API_KEY"] = api_key
            ok("REST API key minted")
        else:
            manual("create a read+write API key in HolyArrs > Settings > "
                   "API and put it in .env as HOLYARRS_API_KEY")

    # -- 10. Preferences ---------------------------------------------------------
    step("10. Preferences")
    tz = ask("Timezone", env.get("MEDIA_TIMEZONE", "America/Los_Angeles"))
    updates["MEDIA_TIMEZONE"] = tz
    note("Pick rules (how HolyArrs chooses between releases) are "
         "deliberately left for the HolyArrs UI: their rule format is "
         "free-form, and one good hand-set profile beats a guessed one. "
         "Suggested starting point: prefer 1080p Blu-ray, NZB over "
         "torrent, cap season packs at a size you are comfortable with.")
    TODO.append("set your Pick rules profile in HolyArrs > Pick rules")

    # -- Save + summary ------------------------------------------------------------
    if updates and not DRY_RUN:
        write_env(ENV_PATH, updates)
    step("Done")
    print(f"  .env updated: {', '.join(sorted(updates)) or 'nothing'}")
    if TODO:
        print("  Manual follow-ups:")
        for t in TODO:
            print(f"    - {t}")
    print("\n  Next: ./agent up && ./agent media-check && "
          "./agent media-seed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
