# Current repository ownership: backend and local app

The earlier monorepo consolidation below is historical. The owner subsequently
chose two private repositories with clear names:

- MayankTahil/agent (main): backend API, reasoning, memory, goals, scheduling,
  specialist tools and provider sign-in/configuration; host specialist onboarding skill.
- MayankTahil/agent-voice (main): local Mac UI, Wispr input, chat/Inbox, speech,
  packaging and the agent-voice-client host support skill.

Client history is extracted with git subtree split from clients/macos at agent
56cf74b; no backend implementation, credentials, builds or state are imported into
the new repository. Full source provenance is retained. The backend keeps a small
compatibility launcher which explicitly locates the separate checkout.

Shared API/capability behavior is unchanged. No runtime state migration is needed;
existing installs continue using their current app identity, Keychain and volumes.
Only the backend source/check workflow and frontend source/test paths change.
Standalone client tests use synthetic protocol fixtures. Setting
AGENT_BACKEND_SOURCE to the candidate backend selects actual API, Inbox and catalog
modules, so cross-repository acceptance continues without copying backend code.

Acceptance: independent Python suites, real-backend client mode, native app build,
backend type/memory/Compose checks and secret scans. Deployment is separate from
source publication. Rollback uses the preceding source revisions, not state resets.
The old agent-os-voice and pi-os-voice repositories remain archived; their monorepo
redirect is historical. Current app work belongs only in agent-voice.

## Historical consolidation record


Active development belongs in `MayankTahil/agent`. The macOS app source is
`clients/macos`; backend source, provider integrations and host onboarding skills
are maintained alongside it. The consolidation was prepared on `codex/agent-voice-consolidated` for merge
into `main`; new installations and forward development use `main`. Source
publication does not update an existing deployment. See [fresh installation](install.md).

## Included histories

- `codex/macos-voice`: the standalone agent's native macOS client.
- `codex/codex-integration`: backend connection/delegation for Codex, Claude and
  Perplexity.
- `codex/voice-provider-reconciliation`: Wispr input, silent chat, speaking and
  Inbox UX, private provider cards, configuration and specialist onboarding skill.
- Current `main` at `6eeffe4`: durable goals, scheduled checkpoints and independent
  review receipts. Goal control and owner notification tools are both retained;
  the `voice`, `goals` and `goal-review` host commands coexist.

The first two feature tips are ancestors of the reconciliation branch. The
consolidated branch retains them and merges main rather than duplicating their
commits. Older feature tips are fully included historical references. The old draft
Mac frontend PR is superseded; there is no unpublished parallel unit of work
on the reviewed GitHub branches. New milestone 4.1 planning from main is also
retained; those planned investigations are not claimed as implemented.

## Historical voice repositories

`agent-os-voice` main at `602b994` is the original local speech / Workspace-gateway
client. `pi-os-voice` main at `d66c93b` descends from that same history and adds one
private connectivity update: explicit loopback proxy, trusted CA support and
its associated tests/docs. It is a continuation, not a separate modern Bilbo app.
Both use Agent OS Voice's `local.agentos.voice` identity and Workspace gateway
protocol. The current Agent Voice uses `local.agent.voice` and the standalone
agent API, with different credentials and data locations.

Those historical connectors and their local conversation model are not copied
back into the active app: that would restore the superseded Workspace protocol
and conflict with the current backend-owned conversation. Original source hashes
remain in upstream.json. The proxy/CA adaptation is retained in the historical
repository for recovery; it is not claimed as an active Agent Voice feature.

The old repositories are superseded references, with notices directing developers
to this checkout. Archiving preserves source and release history; it does not
remove installed apps, user data, accounts or credentials. Only this repository
contains the actively maintained voice implementation.
