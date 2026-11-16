# Save the baseline and redeploy

The baseline is the maintained source plus explicit deployment configuration.
Docker volumes hold an installation's accumulated state. Preserve both when
continuing an existing agent; use new state when testing a fresh installation.

## What must be saved

| Material | Authoritative location | Recreation behavior |
| --- | --- | --- |
| Identity seed | `pi/IDENTITY.md` in source | Copied only when `/data/identity.md` is absent |
| Operating prompt, tools, skills and adapters | `pi/APPEND_SYSTEM.md`, `pi/`, `src/`, dependency locks | Baked into images; rebuild to deploy source changes |
| Current owner's identity, conversations, traces and delegate receipts | `agent-state` volume | Retained when containers are recreated with the same volumes |
| Experience journal and Letta state | `memory-state` volume | Retained independently of the agent container |
| Graph, knowledge corpus and knowledge service configuration | `graph-data`, `knowledge-data`, `knowledge-home` volumes | Retained independently of the agent container |
| Reflection controls, preferences, schedules and receipts | `dream-state` volume | Existing controls take precedence over initial environment defaults |
| Model routes, keys, internal tokens, ports and Compose selection | Host `.env` and its selected private Compose overrides | Must be retained separately; these are not Docker volumes |
| Task files | Host `WORK_DIR`, normally `work/`, mounted at `/workspace` | Remain on the host; deleting volumes does not clear these files |
| CLI selection and local backend profiles | Host `private/` | Preserve separately when restoring the developer environment |

`/data/pi/SYSTEM.md` is generated from the saved identity and the image's operating
prompt. Edit those sources, not the generated file. Changes made only inside
container `/app` are disposable. A volume is persistent storage, not a backup.

The 2026-10-17 lab inspection confirmed the source identity, operating prompt,
memory/specialist extensions and knowledge/specialist skills match the agent's
running image. A downstream checkout must include the committed baseline with
this guide, the workbench and backend helpers, and the identity seed. The earlier
`f7ff594` base predates these additions. Record the selected commit and inspect
`git status --short` before distributing a derivative; a clone does not include
uncommitted edits. Keep private configuration and runtime state out of Git.

## Recreate the existing installation

Retain the same checkout configuration, Compose project name, named volumes and
workspace path. Finish active turns, delegates and scheduled work before lifecycle
changes. For an agent image update, run from the Docker-host checkout:

```sh
docker compose config -q
docker compose build agent
docker compose up -d --no-deps --wait agent
./agent desk --no-start
```

This keeps identity and conversation state and reconnects the developer workspace.
It updates only the agent service; changes to other services require their own
reviewed deployment. Ordinary `./agent down` retains named volumes. Reusing the
same project after removing containers reconnects those volumes; that is a
continuation of the same installation, not a fresh-state test. Do not use
`docker compose down -v` for a normal restart or model change.

## Test a fresh installation

Keep the current installation available while creating a separate sandbox:

1. Start from a complete reviewed source snapshot in an unused directory. Until
   these changes are committed, include nonignored new source files as well as
   tracked files. Exclude `.env`, private data, workspace contents and dependency
   caches. Preserve executable modes and record source hashes.
2. Run `./agent init` there to generate new internal tokens. Configure a unique
   `COMPOSE_PROJECT_NAME`, unused agent/workbench ports, an empty dedicated
   `WORK_DIR`, and distinct local image tags. Use project-scoped volumes without
   shared names, external volumes or mounts from the original installation.
3. Supply the authorized gateway and model settings privately. Reuse provider
   credentials only where authorized; do not copy the old internal service tokens
   or database password. Preserve the distinction between the conversational
   model and the memory/reflection models. See [backend configuration](model-backends.md).
4. Choose the source identity seed before first boot. For synthetic interrogation,
   set `DREAMING_ENABLED=false`; new state should have no scheduled tasks. Do not
   import test memories or conversations into the baseline.
5. Validate Compose, deploy with `./agent up`, and attach with
   `./agent desk --attach-only`. Check actual mount names, identity, model, empty
   history, paused reflection and a real tool call. A healthy endpoint alone is
   insufficient evidence of a successful model-backed deployment.

For the existing Qwen lab, the agent-only Qwen settings are in the private lab
override and `private/model-profiles/qwen-chat.json`; the common `.env` model still
serves auxiliary roles. Those private settings do not accompany a fresh clone.
The committed `deploy/model-profiles/qwen-chat.json` is a credential-free starting
profile for the conversational role; each installation supplies its authorized
endpoint and separate auxiliary configuration. The [fresh capability report](capability-baseline.md)
records the routes actually tested and their remaining limitations.
The optional Codex sandbox overlay is also explicit deployment configuration;
see [specialists](specialists.md) before enabling and testing it on another host.

The docs repository's `interrogation` skill provides the full fresh-sandbox
procedure. `/interrogation sandbox NAME` is a coding-agent skill request;
`./agent interrogation` in a terminal only attaches to existing installations.

## Recovery checkpoint versus full backup

A source/configuration checkpoint can reproduce the baseline without carrying
old conversations or test memories. It should include source archives, base Git
revisions, file hashes, private deployment inputs and the saved identity, with
private files readable only by their owner. Record explicitly whether it includes
runtime volumes and workspace contents.

To preserve the whole existing agent before deleting any state, take a consistent
backup of all six named volumes and `WORK_DIR` while all writers are stopped,
alongside the private host configuration. Preserve ownership and modes, verify
restoration in an isolated project, and keep a copy outside the host before
depending on it for host-loss recovery. Live file copies of database volumes do
not establish a consistent backup. No destructive reset or full restore drill was
performed by the baseline inspection.
