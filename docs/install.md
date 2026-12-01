# Fresh installation: agent backend and Agent Voice

This is the installation path for a new owner, without the developer's saved
credentials, app, model cache or private deployment overrides. Backend source is maintained in `MayankTahil/agent`, on `main`;
Mac source is maintained separately in private `MayankTahil/agent-voice`, on `main`. The repository is
private: the new owner needs GitHub access before cloning. Clone the client repository only when building the Mac app. No special backend
feature branch is required.

## 1. Prepare the backend host

Install Git, Python 3 and Docker with Compose v2. Linux or Docker on macOS can
host the backend. Provide a tool-capable OpenAI Chat Completions endpoint and
its exact model ID; local inference is optional. See
[model compatibility and auxiliary roles](model-backends.md). Required endpoint
credentials are supplied by the owner, never included in the clone.

```sh
git clone git@github.com:MayankTahil/agent.git
cd agent
git switch main
./agent init
```

Edit the newly generated `.env` privately: set `LLM_BASE_URL`, `LLM_MODEL`, and
`LLM_API_KEY` if required. Keep the generated internal credentials; do not copy
another installation's tokens. For a model on the Docker host, use
`host.docker.internal`, not `localhost`, in its URL. Multiple installations need
unique Compose project names, ports, work directories and image tags; see
[redeployment](redeployment.md).

```sh
./agent up
./agent status
./agent ask "Say hello and tell me which tools are available."
```

The first command builds the pinned services and downloads dependencies. Memory
projections may download their embedding model. The final command calls the
owner's model and can incur its normal usage charges. A healthy container alone
does not verify model/tool compatibility. Enable specialist credentials only
when needed. Codex inside Docker additionally needs a working nested sandbox:
follow [the Codex overlay and boundary check](specialists.md#codex-inside-docker).
Do not bypass its sandbox to make onboarding pass.

## 2. Install the separate Mac client

Follow [agent-voice installation](https://github.com/MayankTahil/agent-voice/blob/main/docs/install.md).
It builds independently of the backend and supports HTTPS or an existing SSH
forward to the backend's loopback API. A remote Mac needs only the client API
token, entered privately in Settings, not a copy of the server's .env.

For a backend deployment on this Mac, clone agent-voice beside this checkout and
use the compatibility launcher:

```sh
git clone git@github.com:MayankTahil/agent-voice.git ../agent-voice
./agent voice --client-repo ../agent-voice
```

Alternatively set AGENT_VOICE_REPO to the trusted client checkout. The backend
launcher delegates to that client's scripts/connect.py; it contains no Mac UI,
models or client build implementation. To type, choose Mac system voice for a
first run without model downloads; Wispr and input permissions are needed only
for Wispr dictation. See the client guide for details.

## Release boundaries and upgrades

The source build is locally ad-hoc signed, not Developer ID signed or notarized.
This is a developer/source installation, not a signed public App Store release.
Keys, histories and models are installed locally; none ship in Git. Backend
credentials persist in its named volumes across ordinary Compose down/up.
Do not use `down -v` for normal updates. Mac updates preserve Application Support
and Keychain, though macOS may ask for Keychain approval after a changed build.
Record the chosen Git commit for both hosts; deploy matching main revisions for
the bundled client/API contract. An existing deployment does not update merely
because main was merged; follow [the upgrade guide](redeployment.md).

## HolyArrs API key scopes (media stack)

The agent's REST API key (`HOLYARRS_API_KEY`) holds exactly two of HolyArrs'
coarse API key scopes:

| Scope | Used for |
|---|---|
| `read` | GET routes that hand out no secrets: library browsing, download state and failure reasons, request lists, health |
| `write` | Every other non-admin route: making asks, submitting download decisions (turn down / search / import), removing a download with re-search |

Deliberately excluded: `admin` (people, invites, API keys, passwords,
restore), `control` (part switches, whole-app restart/shutdown), and
`health_read` (a monitoring-only subset of `read`). The MCP key is a
separate key with the `mcp` scope plus permission groups (See + Add); an
AI key holds no other scope.

`./agent setup` creates the REST key with exactly `read,write` (via the
headless bootstrap's `HOLYARRS_API_KEY_SCOPES`, or the fallback key-mint
call). For a manual install, create the key in **Settings → API** with
read + write.

Note the separate vocabulary: the fine-grained names in
`plugin/holyarrs-plugin.json` (`library.read`, `downloads.decisions.change`,
`pages.home-widget`, …) are *plugin* permissions, approved per plugin in
HolyArrs' UI. They are not API key scopes — HolyArrs refuses to start if
they appear in `HOLYARRS_API_KEY_SCOPES`.

## HolyArrs bridge plugin (media stack)

The Go plugin in `plugin/` connects HolyArrs to the agent in real time: it
forwards library/download events to the agent API as they happen (so
play-when-ready and failure handling react in seconds, not at the watcher's
15-minute cadence) and declares the Fresh Trailers home widget. It is an
accelerator, not a requirement — without it, the watcher covers the same
ground more slowly.

Install (developer mode, unsigned local build):

1. Stage the plugin into HolyArrs' developer folder:
   `docker compose --profile install-plugin run --rm plugin-install`
   (builds for amd64/arm64/armv7 and copies the host-arch binary +
   manifest to `/config/plugins/_dev/holyarr-agent/`).
2. In HolyArrs: enable **developer mode**, then install **HolyArrs Agent**
   from the developer folder (Settings → Plugins).
3. In the plugin's settings, set **Agent API URL** (default
   `http://agent:8787` — the agent container on the Compose network) and
   **Agent API token** (`AGENT_API_TOKEN` from `.env`).
4. In the plugin's **Network** settings, add the agent as a custom host
   with its port: `agent:8787`. (Plugins can only reach listed hosts;
   LAN names need this owner-added entry.)
5. Approve the **workspace** folder (read) so the plugin can read
   `/workspace/media/trailer-manifest.json` for the widget. The stack
   mounts the agent workspace read-only into the HolyArrs container for
   exactly this.
6. Approve the plugin's events and its one action (`pages.home-widget`).

After plugin code changes, re-run step 1 and reload the plugin from the
developer folder.
