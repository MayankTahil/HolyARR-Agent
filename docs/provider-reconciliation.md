# Agent Voice provider reconciliation

The voice feature checkpoint e98a186 is reconciled with agent's provider branch
4408e53a107c589b34f9f17cf99fc1b686f2edff. Development continues on
codex/voice-provider-reconciliation in agent-voice-wispr. The adjacent
bilbo-backend directory retains private deployment configuration; its new private
Compose overlay builds agent/memory/dreamer from this maintained source tree.
The lab deployment remains independent.

## Contracts retained

- /v1/chat accepts both memory_project and response_instructions. The private
  preference file, companion session, memory validation and capability receipts
  share the turn environment without changing the user's message.
- /v1/notifications and /v1/summary remain available and advertised. App Stop
  mutes speech, silent chat replies remain silent, and unrelated ordinary replies
  never become notifications.
- ProviderConnections and the shared pi-delegate replace duplicate Codex tools.
  Named provider tools remain available when older Pi sessions resume and after
  bounded memory repair settles.
- Client-only authenticated catalog/view/submit messages stay out of model tools,
  transcripts, summaries, audio and diagnostics. The app's secure input clears
  after submission and challenge/provider changes. HTTPS browser URLs must match
  the provider catalog's hosts and exact paths; only approved OAuth routes allow
  query parameters. Existing Codex-only servers retain their legacy card.
- Independent provider cards do not overwrite a different pending card during
  polling. Pending cards can be selected when more than one flow is active.
- Login uses the persistent provider home; established account selection is
  explicit. The legacy saved Codex login is selected on upgrade after checking
  connection, without replacing credentials or silently enabling gateway billing.

## Acceptance

158 backend tests, 32 client/support tests, TypeScript, the response-preference
check, 17 memory-guard fixtures, synthetic native UI checks and isolated packaged
Pi discovery/onboarding/delegation checks passed. Synthetic Claude and Perplexity
connection cards, chat response transition and Inbox were visually inspected.
These checks do not establish a completed real Claude account or native
Perplexity key connection; those require the owner's manual provider step.

The first packaged fixture failed because its temporary fake delegate lived on
an execution-disabled tmpfs. Repeating with exec enabled only on that isolated
fixture mount passed. The real installed Codex sandbox preflight also exposed
blocked namespace creation under Bilbo's default Docker seccomp policy. The
integration's scoped profile is applied only to Bilbo's agent, then checked with
synthetic file/write/network boundary tests. It does not disable sandboxing.

## Deployment and rollback

Check the local client and backend turn lock before service replacement. Preserve
SQLite-consistent snapshots, account state, identity and sessions privately before
memory migration. The private backup receipt retains original service/image IDs.
Recreate only this deployment's memory, agent and dreamer; knowledge and graph
containers and other deployments retain their identities. Source rollback cannot
undo a SQLite migration; restore the corresponding private snapshots when needed.
No state volumes are removed and no credentials enter Git.


## Live reconciliation evidence

On the upgraded bilbo-voice deployment, the original saved Codex login remained
connected and was explicitly selected as account mode. A natural-language parent
turn invoked codex_delegate; Codex read a random mounted file and returned its
exact contents, independently checked by the host. A second natural-language
turn invoked provider_login for Claude and produced a real CLI browser challenge.
An ordinary follow-up completed while that challenge was pending; the test then
cancelled it. Perplexity's private key card reached awaiting_input without a key
submission or verification charge. Synthetic Inbox publish/receive/read and a
bounded live summary also passed. Private receipts and backups remain outside Git.

## Onboarding template qualification

The host developer skill generated Gemini's runtime instructions and a separate
Nova blueprint fixture without activating an incomplete provider. Its structural
validator and behavioral scaffold test passed. The Gemini adapter obtained a
real official accounts.google.com browser-code challenge both on the host and
inside the packaged container, then cancelled the isolated probes. Six new
regressions cover private PTY input, stale/wrong-session/repeated submission,
cancellation, persistent cache recovery, credential-route isolation, bounded
nonsecret settings and actual terminal-result parsing. Packaged real-Pi tests
exercise registry discovery, Gemini named delegation and configuration with an
offline synthetic model. Real Gemini account approval and task execution are
qualified separately after the owner completes the private browser step.


The owner completed Google's private browser step and the persistent account
cache became connected. The first real task failed: Google returned
IneligibleTierError (RESTRICTED_DASHER_USER). The parent then read the fixture
itself; that result is explicitly rejected as Gemini execution evidence. The
acceptance probe now requires a successful Gemini receipt and forbids parent
fallback. Real execution remains blocked on an eligible account/project.

This live probe also exposed two packaging requirements missed by mocked tests:
Gemini rejects system settings under non-root-owned run directories and requires
explicit workspace trust for headless work. Settings are now public, root-owned
image policies for each auth/access mode; only the requested workspace is
explicitly trusted. Shell, hooks, MCP and extensions remain disabled. A known
Google eligibility error now returns a safe actionable message to Bilbo.

The repaired deployed image loaded its root-owned settings without security or
workspace-trust warnings. A direct official CLI probe still returned the Google
eligibility error; no successful Gemini inference is claimed. Gemini and Codex
account selection and cached connected state both survived agent/dreamer service
recreation. Memory, knowledge and graph containers retained their identities.
The full 164-test backend suite passed after policy changes; the subsequently
added sanitized eligibility-error regression also passed (seven focused tests).
