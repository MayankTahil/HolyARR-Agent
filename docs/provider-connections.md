# Backend provider connections

This change adds a client-neutral onboarding contract and named delegation tools
to the maintained agent repository. It reuses the Codex login supervisor from the
local Bilbo feature work and adds Claude Code and Perplexity adapters. No frontend
source or live deployment is changed by applying this branch.

The existing failure was an execution-context mismatch: interactive Codex used a
saved account and plugins, while gateway delegation received an empty application
home. Login and execution now share a persistent provider home when the owner
selects native access. The default remains the existing configured route.

## Contract and ownership

The agent API owns `/v1/provider-auth`, protected by the existing bearer token and
no-store responses. This is a single-owner service, not a separate client security
boundary: `session_id` associates a pending challenge with its requesting chat.
Provider-owned OAuth implementations handle login. Credentials are never exposed
through Pi tool results. The frontend owns rendering/input and browser opening.

All requests include `provider` (`codex`, `claude`, `perplexity`), `action`, and
`session_id`. Omitting provider/session retains the previous Codex/default behavior.

| Action | Caller / effect |
| --- | --- |
| `start` | Pi or client: begin native connection, return promptly |
| `status` | Pi or client: read account/credential state, never return challenges |
| `check` | Pi or client: check account login; Perplexity makes a small verification request |
| `cancel` | Pi or client: cancel this chat's pending manual step |
| `use_configured` | Explicitly select existing environment/gateway credentials |
| `view` | Client only: retrieve this chat's private card fields |
| `submit` | Client only: submit `login_id` and `value` directly; never through `/v1/chat` |

The Pi `provider_login` schema excludes view, submit, and secret fields. Clients
must keep these requests out of transcripts, summaries, speech, diagnostics, and
notification history. HTTP payloads are not access logged. A failed login never
returns raw CLI output or upstream error bodies.

Responses include `provider`, `protocol_version: 1`, `method`, `state`,
`requested_here`, `manual_action`, `selected_mode`, and a safe `message`.
Client-only `view` responses may include `login_id`, `verification_url`,
`user_code`, `input_kind`, `input_optional`, and `expires_at`.

| Provider | method | Manual step |
| --- | --- | --- |
| Codex | `device_code` | Open the verified OpenAI URL and enter its displayed code |
| Claude Code | `browser_code` | Open the CLI-generated Claude URL; if supplied by the browser, return its authorization code in secure input |
| Perplexity | `api_key` | Create a developer API key and enter it in secure input |

The existing Agent Voice card only understands Codex and allowlists
`auth.openai.com`. A future frontend change must add provider labels, the Claude
OAuth hosts/path with query parameters, and secure input for browser codes/API
keys. Discover support via `/healthz` capability `provider_auth_v1`. Keep the same
start/card/check/cancel experience; do not send these fields to the model. Native
Perplexity keys always go to api.perplexity.ai, never a configured gateway.

States include disconnected, starting, awaiting_browser/awaiting_input, verifying,
connected, credential_saved, pending_elsewhere, cancelled, expired, interrupted,
and failed. Only the requesting chat can view or submit a challenge. Challenge IDs
prevent stale or repeated submission. Manual steps expire after 15 minutes and do
not survive service restart. Established credentials and explicit selection do.
Perplexity verification is asynchronous, may incur a small API charge, and is never
automatically retried. Submission cannot be cancelled once verification starts.
After restart, `start` checks the saved Perplexity credential before asking for a
replacement. Status checks alone never change the selected credential route.

## Execution, compatibility, and rollback

`/data/provider-auth/<provider>` stores private account state or a mode-0600 API
credential, plus an explicit selection.json. Ordinary gateway environment settings
are retained. Selecting account mode strips competing provider credentials and
uses CODEX_ACCOUNT_MODEL / CLAUDE_ACCOUNT_MODEL instead of gateway aliases.
PERPLEXITY_NATIVE_MODEL defaults to sonar. Optional absolute CODEX_CLI / CLAUDE_CLI
paths permit host-installed CLIs; Docker uses its pinned installed binaries.
A host login is not automatically copied into a container.

The named codex_delegate, claude_delegate, and perplexity_research tools share
pi-delegate with specialist_control. Source protections remain: bounded workspace
briefs, serial execution, scoped read/edit permissions, Codex sandbox preflight,
timeouts, interruption forwarding, and independent outcome-verification receipts.
Private temporary briefs are removed after the attempt. Resumed Pi conversations
activate the new tools without discarding their current tool selection.

Claude account mode uses the installed CLI's account login and persistent config
home. It omits bare mode (which suppresses normal discovery) but keeps the existing
Read/Glob/Grep plus optional Edit/Write tool boundary. Bash and MCP tools are not
allowlisted. Configured Claude retains its existing gateway/minimal-mode behavior.
Perplexity retains citation/completion metadata and both configured API formats;
the native key flow uses Sonar chat completions. No browser-subscription scraping
or invented Perplexity OAuth flow is used.

Persistent credentials do not imply persistent consultant conversations. Codex and
Claude still run independent nonpersistent turns; Perplexity sends one scoped
prompt. Native session/response continuation is a separate next milestone.

Deployment requires rebuilding only the agent image and deliberately recreating
that service when idle; data lives in its existing state volume. No automatic
migration of manually configured homes occurs. Rolling back source ignores these
new private directories; select use_configured before rollback to make intent
explicit. Do not delete state volumes to undo a source change. Parallel goal/UI
work must merge these focused backend changes rather than replacing their modules.

## Acceptance and evidence

Synthetic subprocess tests exercise browser/code handling, credential persistence,
wrong-session/stale/repeated input, cancellation, expiration, unsafe URLs, process
interruption, API-key verification failure, and credential/endpoint separation.
Codex login/result regression tests retain the feature implementation's coverage.
The installed Claude 2.1.296 login command was probed in an empty temporary home:
it emitted a Claude OAuth URL and the optional code prompt; the probe was cancelled.
A complete real account login still requires the owner's browser approval.

Validation on 2026-10-17, based on parent source
`83041f0819d2bedb1bfaca0708ac5ddd21b60fcb`, in `codex/codex-integration`:

- Python: 142 tests passed, including 12 provider-connection tests. The provider
  suite was repeated after the saved-key reconnect change.
- TypeScript compilation, 17 memory-guard fixtures, real Pi memory regressions,
  and Compose validation passed.
- A separate image built from the repository Dockerfile. The packaged Pi fixture
  passed as UID 1000 with external networking disabled: all four tools discovered,
  onboarding correlated to its chat, private fields withheld from model results,
  resumed tool availability, named delegation and temporary-brief cleanup.
  The final image also passed service startup and health/onboarding endpoint
  checks as its normal user. Its image configuration digest is
  `sha256:446cf3977ae8d4fc932d418d25107023972be334660e34f056a6b10d8b881cae`.
- The packaged Claude supervisor obtained a real browser-login challenge and
  cancelled it successfully in an empty home. This did not complete account login.
- Configured gateway calls passed: Claude read a random file fixture and returned
  the exact marker; Perplexity returned a completed answer with 20 source records.
  These calls used the pinned installed runtime image
  `sha256:82ce46b8e2caafa8aadd02432f92325b0f4e065463181e22f34a2e0f78f2616a`
  with candidate source mounted. They do not qualify native account/key routes.

The initial image build failed fetching pip because of a DNS lookup failure; a
retry succeeded using the cached dependency layer. The first runtime fixture
misread structured user content as a string; correcting that checker made its
delegation assertion exercise the intended tool. The initial live checker used
temporary storage, so only observed result metadata remains. The checked-in
checker now requires `--output` and retains new receipts and failures there.
No account or native Perplexity key was supplied for end-to-end native access;
the existing frontend still needs the card changes above. Existing deployments
were not recreated during this work.

Reproduce the packaged, no-provider check with a freshly built base image and
`tests/check_providers_runtime.py` mounted read-only in the container. Run it as
the image's default user with networking disabled and an empty writable `/data`.
`tests/check_providers_live.py --output /private/evidence` is an opt-in paid check:
provide only the selected gateway credentials in an isolated container, persist
the evidence directory privately, and inspect the previous attempt before retry.

Qualify separately: (1) login, (2) provider call, (3) required plugin/file tool,
(4) independently checked task outcome. Do not infer steps 3/4 from a connection
smoke. Use exact dates for Outlook probes and retain failed runs without replay.

Sources: [Claude authentication](https://code.claude.com/docs/en/authentication),
[Claude CLI](https://code.claude.com/docs/en/cli-reference),
[Perplexity API keys](https://docs.perplexity.ai/docs/admin/api-key-management).


## Reconciled Agent Voice and extensible providers

Agent Voice 0.10.0 implements the private browser-code/API-key card, provider labels
and simultaneous pending-card selection. The authenticated catalog action returns
public presentation metadata and exact HTTPS browser policies, never challenges
or credentials. The Mac discovers providers from this catalog; adding a supported
card method does not require a provider-specific Swift screen. Refresh/restart the
client after the deployed catalog changes.

pi/providers.json now drives both Python and Pi tool registration. Gemini CLI
0.64.0 adds the official manual Google OAuth flow through a private PTY, with
NO_BROWSER and a persistent /data/provider-auth/gemini home. The CLI performs PKCE
and token exchange; the app submits only the browser return code through the
private card. Pending authorization expires and does not survive restart. Cached
account readiness is separate from successful model execution. Account mode
strips ambient Gemini API keys/Vertex settings and retains the explicit selection.

The named gemini_delegate uses scoped read-only file tools by default. Authorized
edits add write/replace. Admin policy/settings disable shell, MCP, extensions and
hooks; they do not establish an OS filesystem sandbox. Gemini and Claude still
have independent turns, not resumable consultant sessions.

provider_configure supports bounded nonsecret model, default timeout (30–300s),
and Gemini project ID changes. The authenticated /v1/provider-config endpoint
persists them in options.json. It accepts no endpoints, executables or secrets.
A plain configuration read does not select another credential/billing mode.
The maintained host developer skill and scaffold are under
skills/bilbo-specialist-onboarding; generated skills explain usage but do not
install or activate a missing execution adapter.
