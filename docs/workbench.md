# Optional terminal workbench

Run `./agent desk` after configuring `.env`. It ensures the core services and optional
`workbench` sidecar are running, then opens a project-scoped Zellij session. Requirements: Zellij, Python 3
with curses, and Docker Compose. No extra Python packages or global dotfile changes
are needed. The host terminal was exercised with Zellij 0.44.3 on macOS.
On macOS, `terminal/Agent Workspace.command` is also a double-click launcher.
It locates its own checkout and requests a wide terminal window. The older
`terminal/Agent Lab.command` forwards to it for existing profiles.

```sh
./agent desk                         # recover stopped services/panes and open or attach
./agent desk --no-start              # attach without changing containers
./agent desk --attach-only           # attach sidecar only; core must already be ready
./agent desk --attach-only --prepare # prepare sidecar without opening Zellij
./agent desk --session experiment-1  # select a persistent agent conversation
./agent desk --stop                  # stop only the workbench sidecar
./agent desk profile                 # generate a local iTerm profile JSON
./agent desk profile --install       # install/update that checkout's profile on macOS
```

The normal stack does not depend on the workbench. Omit the `workbench` profile
when deploying elsewhere. `./agent desk --stop` leaves the core services running;
an open dashboard will show OFFLINE. Direct `./agent ask`, `./agent chat` and the
agent HTTP API remain available. Detaching Zellij leaves its panels and shell
running; stopping the sidecar is a separate action.

## Select a running agent for interrogation

From a host checkout with the current helper:

```sh
./agent interrogation                 # numbered picker of running agent stacks
./agent interrogation --list          # list without changing anything
./agent interrogation agent-lab       # exact running Compose project name
./agent interrogation agent-lab --prepare  # sidecar setup without opening a TUI
```

Names and checkout/configuration paths come from running Docker Compose labels.
The list marks older or unavailable host checkouts as incompatible. Attachment
uses the selected installation's original project and Compose files, not the
invoking checkout's defaults. It requires the whole core to be ready and starts
only `workbench` with `--no-deps --no-recreate`. It skips credential initialization,
retains a ready sidecar, and never recovers a stopped core as an attachment step.
It does not change prompts, memory, identity, or the selected conversation unless
`--session` is supplied. `--prepare` also leaves existing terminal panes alone.
Missing sidecar configuration needs local setup; core credentials must be preserved.

For zsh, source the bundled completion file from this checkout:

```sh
source terminal/interrogation.zsh
interrogation                         # same picker
interrogation agent-                  # press Tab to complete a compatible running name
```

The file defines the command and dynamic completion; it does not edit dotfiles.
To keep it in new shells, source its absolute path from your `.zshrc`. Discovery
and completion perform read-only Docker metadata calls, not model calls.
Run on the Docker host; remote use requires SSH. These commands attach existing
installations. The separate Claude-compatible `interrogation` skill in `pi-os-docs`
also supplies `/interrogation sandbox [NAME]` for a fresh isolated installation.
A new conversation on an existing agent still shares its memory and workspace.

## Deploy and attach on any developer's host

Use a native macOS or Linux terminal on the Docker host, or SSH into that host.
The host needs Python 3 with curses, Zellij, and access to its local Docker engine
through Docker Compose. iTerm is optional. The loopback API URLs, workspace bind
mounts, and Develop shell assume the terminal client runs on the Docker host;
pointing the laptop's Docker context at a remote engine does not move this client.

From your checkout, initialize and deploy once:

```sh
./agent init
# Edit .env privately for your LLM endpoint, model, and optional credentials.
# For another installation on the same host, use a distinct Compose project,
# unused AGENT_PORT and WORKBENCH_PORT, and separate work/state storage.
./agent up
./agent desk
```

`up` deliberately builds/deploys the core stack. `desk` checks the engine and
configuration, then starts missing or stopped services with `--no-recreate` and
waits for health. If everything is already ready, it skips Compose startup entirely.
Existing containers are preserved; image/configuration updates require a deliberate
`./agent up` or targeted build/update. A fresh installation may need image builds.
Startup is serialized when multiple windows open together. The launcher then
opens or reattaches to this checkout's Zellij workspace. Each checkout derives a
different workspace name from its absolute path. The wrapper uses the checkout's
Compose settings and discovers the sidecar's port/token from its local `.env`.
No user name, agent name, machine address, or private key is embedded in the launcher.

On a later terminal connection, use `./agent desk --no-start` to open or attach
without building or restarting containers. Normal `./agent desk` also recovers a
stopped core stack. If Docker itself is unavailable, start the host engine first.
Configuration and health failures stop startup with an actionable message. The
GUI launcher keeps the error visible until Enter is pressed.

Before attaching, the launcher restores missing standard tabs/panes and reopens
exited repository-owned panes. It retains live processes and custom tabs. This
repairs a stale Develop shell after a Docker restart and a closed Cockpit without
resetting conversations or the whole Zellij session. Missing tabs return to their
standard order; a restored individual pane may need resizing. Source/model requests
are never automatically replayed by workspace recovery.

The conversation and diagnostic panes connect to the sidecar. The Develop pane
uses `docker compose exec` from the host to open Bash in the agent container.
The sidecar never gets the Docker socket or hosts an operator shell.

## Reusable iTerm profile

From the checkout on a Mac, run:

```sh
./agent desk profile --install --name "Agent Workspace"
```

Choose that name in iTerm's **Profiles** menu. The profile runs the generic launcher,
so opening it ensures core/sidecar readiness and attaches to the recovered workspace
or creates the standard five-tab layout. Configure the endpoint in `.env` first.
It inherits your normal font/colors; Zellij supplies the workspace theme and controls.

The installer writes one checkout-specific JSON file under
`~/Library/Application Support/iTerm2/DynamicProfiles/`. Its stable GUID makes
re-running the command update the same profile, while different checkouts get
different profiles. `--name` sets a display label, independently of agent identity.
It leaves the default profile and other profiles alone. The command does not start
Docker, call a model, or open a terminal during installation.

To inspect a profile first, omit `--install`; the JSON is saved to the ignored
`private/workbench/iterm-profile.json`. The generated file contains your checkout's
absolute path, so regenerate it on each machine. If you move the checkout, remove
the old generated file from DynamicProfiles and install from the new location.
Removing that file removes the profile without deleting any agent state.
Reinstalling regenerates its settings; keep custom styling in the parent profile.
This follows iTerm's [Dynamic Profiles mechanism](https://iterm2.com/documentation-dynamic-profiles.html).

For another terminal application, set its startup command to the following,
substituting your actual checkout path:

```sh
/bin/sh "/absolute/path/to/agent/terminal/Agent Workspace.command"
```

## Remote Docker host and reconnects

Install the repository and host dependencies on the remote machine. SSH into it
to run `./agent init`, configure `.env`, and deploy with `./agent up` and `./agent desk`.
After setup, a terminal profile on your laptop can use this command (replace the
SSH destination and checkout path):

```sh
ssh -t developer@docker-host 'cd /srv/agent && ./agent desk --no-start'
```

The pseudo-terminal is required for Zellij/curses. Zellij and the client run on
the remote host, next to the loopback sidecar; no API port forwarding or public
port binding is needed. The laptop needs an SSH client and terminal. Use the
remote shell's configured PATH to make Python, Docker and Zellij available.
The generated iTerm profile targets a local checkout; use the SSH command above
for a remote profile instead.

Detach with `Ctrl+o`, then `d` before closing the window or SSH connection. The
workspace and Docker services remain running on that host. After a host reboot
or Zellij exit, the launcher creates the layout again; durable agent conversations,
memories and task receipts are in Docker volumes, while workspace selection is in
`private/workbench/`. Unsaved terminal input and shell processes are not durable.
If an agent restart leaves Develop showing an exited shell, reopen the workspace
profile to repair it, press Enter in that pane, or run `./agent shell` from a host terminal.

Profile creation, installation, checkout relocation, and live terminal attachment
are tested on macOS. Opening the installed profile through iTerm's menu remains a
manual check. The SSH procedure uses the same host launcher but has not been
qualified against a remote deployment in this lab.

## Layout and controls

| Tab | Views |
| --- | --- |
| 1 Cockpit | Conversation, live tool activity, service reachability |
| 2 Evidence | Tool arguments/results, assistant explanations, stderr, saved runs and reported usage |
| 3 Memory | Experience journal, evidence, reflection receipts and explicit preferences |
| 4 Operations | Task definitions, execution receipts and projection queue |
| 5 Develop | Agent container shell in `/workspace`, host repository Git status/diff summary and operator commands |

Use a wide terminal (around 150 columns by 45 rows works well). Click a pane to
focus it. `Ctrl+p`, then arrows, moves focus; `Ctrl+p`, then `f`, zooms a pane.
`Ctrl+t`, then `1`–`5`, selects a tab; `Alt+1`–`Alt+5` also works if the terminal
sends Alt keys. `Ctrl+o`, then `d`, detaches. `Ctrl+g` locks/unlocks Zellij's keys
for applications that need them. Escape leaves a Zellij navigation mode.

In Conversation, Enter sends; `Ctrl+e` inserts a newline, `Ctrl+u` clears the
draft, and Page Up/Down scrolls. Bracketed paste preserves newlines without
submitting. Only one message is submitted at a time. A failed request preserves
the draft and is **never automatically retried**: an uncertain timeout can follow
real side effects. Closing a pane or stopping the sidecar does not cancel an
already accepted agent turn.

| Conversation command | Effect |
| --- | --- |
| `/session NAME` | Start/resume a named conversation; follow its latest trace |
| `/project NAME` | Change the memory namespace being inspected |
| `/run ID` | Pin one saved trace |
| `/run latest` | Follow new turns in the selected conversation |
| `/export` | Save the current redacted snapshot under `private/workbench/exports/` |
| `/help` | Toggle controls |
| `/quit` | Close this conversation pane |

The run picker in Evidence uses arrows and Enter. Selecting a run also selects
its conversation across all panes. **The project selector only changes the view**;
tell the agent which memory project to use in your prompt. UI selection is shared
by all clients attached to this checkout. Keep one owner conversation active at a
time. `./agent observe` lists recent session names for resuming older work.

An idle workbench does not hold Pi's turn lock, so scheduled work can run between
messages. The native `./agent chat` terminal does hold that lock while open; close
it before submitting through the workbench.

## What the sidecar observes

```mermaid
flowchart LR
  UI[Zellij + terminal client] -->|authenticated chat| Sidecar[Optional workbench]
  Sidecar -->|fixed chat route| API[Agent HTTP API]
  Sidecar -->|read-only| State[Sessions / traces / task and reflection receipts]
  Sidecar -->|read-only journal or catalog| Memory[Memory service]
  API --> Pi[Original Pi harness]
  Pi --> State
```

The sidecar polls existing state and fixed health endpoints, with a two-second
snapshot cache. It does not insert an LLM proxy, alter Pi's prompts, or invoke a
model when observing. The relay forwards an explicitly submitted message to the
existing agent API. Original Pi still owns execution, session persistence, tools,
and the turn lock.

The service has a separate generated bearer token, a loopback-only port (8790 by
default), a read-only root filesystem, UID 1000, read-only state/workspace mounts,
no capabilities or Docker socket, and a 256 MiB/0.5 CPU ceiling. It has owner-level
visibility into these volumes and credentials for its fixed internal requests;
it is an optional local diagnostic component, not a multi-user security boundary.

Views include emitted assistant explanations, tool arguments/results, errors,
session text, and recorded input/output/cache/reasoning token counts when supplied
by the provider. Hidden thinking content is excluded. An explanation is an agent's
statement, not proof of its internal reasoning or of task correctness. `settled`
means execution ended; `completed` on a scheduled task means it returned an answer.
Verify actual artifacts and assertions separately. Pricing is unconfigured, so
cost is shown as unavailable rather than zero.

Reads are bounded: recent 100 session files/60 messages, 40 trace files/30 run
summaries, a 2 MB selected trace tail, 30 memories, 20 task receipts, and 6 reflection
receipts. Long tool text is explicitly truncated. Very long turns can lose earlier
tool calls and usage from the retained tail. Interactive native-Pi sessions provide
saved conversation text; full run traces are produced by API/ask turns.

SQLite is opened read-only with query-only transactions. If its WAL files are
unavailable on the read-only mount, the sidecar falls back to the memory service's
existing catalog and health operations. This view includes active/archived
memories and projection counts; it labels the absence of superseded entries and
project totals. It never uses SQLite's `immutable` option on a live database and
never triggers graph recall or Letta synthesis.

Known configured credentials, sensitive object fields, bearer strings and terminal
control sequences are scrubbed before display/export. This is not a general
personal-data anonymizer: tool results can contain arbitrary private content.
Exports and all UI state remain in the Git-ignored `private/` directory. Inspect
them before sharing. The Develop shell runs Bash as the container's normal `node`
user in `/workspace`, sharing the agent's files and installed tools. Open the same
shell separately with `./agent shell`. The adjacent repository panel still shows
the host checkout; repository management commands shown there run from a host
terminal. No service restart is required to open this shell.

## First interrogation: continuing specialist engagements

Use `/session specialist-continuity` and `/project specialist-continuity`, then ask:

> I want you to lead an ongoing collaboration with specialist AIs for this project.
> Inspect your installed delegation tools. Can you start a scoped engagement,
> send follow-up messages to the same native conversation, inspect its state, and
> resume it after restart? Show the tool/schema or runtime evidence for each claim.
> Identify gaps before changing anything. Do not claim continuity from a summary
> you pasted into a new session. Do not send work to specialists yet.

The prior source review found ephemeral Codex sessions, nonpersistent Claude
sessions, fresh per-run specialist homes, and single-prompt Perplexity requests.
Verify against the current checkout before implementing. The suggested bounded
change is to extend the existing adapter with durable, project-scoped engagement
records and native session identifiers, then codify the collaboration practice in
a Pi skill. Keep serial delegation first. A separate orchestration service is not
needed to establish continuity.

Acceptance sequence: consult → clarify → implement → review → revise → restart →
resume. Use an explicit constraint revealed only on the second turn, an actual
artifact, and independent tests. Capture native session IDs for both consultant
and implementer, not just their claims of remembering. Check isolation between
engagements and honest handling of interrupted requests without automatic replay.
Verify each provider/gateway's native continuation support before relying on it.

This workbench supplies parent tool receipts today. Nested specialist session
inspection and engagement lifecycle controls belong to that experiment; they
have not been implemented or qualified here. See [the specialist review](pi-cowboy-evaluation.md)
and [baseline field testing](field-testing.md).
