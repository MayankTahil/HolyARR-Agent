# Validation and limits

The Mac client and its tests now live in separate private MayankTahil/agent-voice.
Client paths/counts in dated evidence below describe the former monorepo. Run
backend checks here and the client standalone/AGENT_BACKEND_SOURCE suites there.
See repository-consolidation.md for the split.

Milestone 2 at `1d6bd9a4157e77f269acff7b5e8f05ffd94e3d6d` passed 102 Python tests,
17 compiled guard tests, pinned TypeScript, real Pi protocol fixtures, shell syntax
and Compose checks. All eight unchanged live baseline turns verified; all eleven
additional memory/lifecycle acceptance checks passed. Letta synthesis timed out,
with correct journal fallback and explicit degradation; graph semantic quality
remains unqualified. See the [development journal](development-journal.md) for
commit-pinned evidence, retained failures and [memory guarantees](memory-reliability.md).

The [2026-10-17 fresh deployment report](capability-baseline.md) covers 24 live
diagnostic turns from committed source, real specialist operations, two agent
recreations and independent outcome checks. It records material failures as well
as passes. The sections below retain earlier protocol and development evidence;
their historical qualification limits should be read with that report.

Validation performed on an ARM64 Docker engine on macOS. The test environment uses
synthetic conversations and a deterministic local Chat Completions fixture; it
does not contain production provider credentials or existing workspace history.

## Main consolidation: fresh-source qualification (2026-10-17)

The consolidated source passed 184 backend Python tests and 32 Mac client/support
tests, TypeScript, prompt composition, 17 memory guard fixtures, shell and Compose
configuration checks. A separate clean checkout (without .env, node_modules,
private overrides or saved app state) generated fresh internal tokens, preserved
them on repeated initialization, and enforced mode 0600 on .env. Its base Docker
image built, and the real packaged Pi runtime passed the offline provider
onboarding/configuration/delegation fixture. The Mac app compiled, packaged and
passed ad-hoc signature verification from that checkout with installation off.
No existing app, Keychain item or backend deployment was replaced.

The full fresh-volume Compose run exposed two stale harness assumptions: the fake
model matched a spaced JSON substring instead of parsing compact durable receipts,
causing duplicate fixture writes and loss of its source preference after
compaction; its final MCP check also used an unsupported `mcp list --json` flag.
The fixture now parses tool JSON, with regressions for compact/spaced receipts and
invalid/non-tool values. MCP checks use the pinned CLI's supported `mcp list`.
Product preference and scheduling acceptance assertions are unchanged. Synthetic
failed-run traces/receipts were retained privately during diagnosis. This changes
the harness, not production memory semantics or past qualification results.

Fresh-stack tests use unique test project/image names, newly generated or synthetic
credentials, empty volumes, and a local deterministic model. These checks establish
source packaging and protocol behavior; they do not establish quality or billing
compatibility for a new owner's chosen real model. Code Assist entitlement,
subjective speech quality and Developer ID notarization remain separate gates.
See [fresh installation](install.md) for the supported source-install path.

## Checks

- 49 Python tests: durable/idempotent writes, correction/forgetting, retries,
  authenticated HTTP, verified native projection contract, provider configuration,
  evidence attribution, dry runs, scheduling, retention-floor races, archive/Undo,
  settings restart persistence, credential-preserving initialization, task queues,
  single execution, busy retries, cancellation races, uncertain-failure handling,
  scheduled-prompt attribution and cron persistence across restarts, observer
  filtering/redaction, CLI argument ordering and bounded malformed-reflection recovery.
- Workbench tests cover scoped/bounded traces, credential and thinking exclusion,
  read-only memory queries and catalog fallback, authenticated fixed-route relay,
  uncertain-failure non-replay, bracketed paste and shared private UI selection.
- Identity tests cover one-time seeding, owner-only permissions, preservation of
  customized text across initialization, prompt composition and reflection isolation.
- TypeScript extension checks and shell syntax checks.
- Compose configuration validation.
- Container builds for the main runtime, CPU memory dependencies and OpenKnowledge.
- Real Pi tool execution against the synthetic endpoint: authenticated API turn,
  persistent session and `memory_record` into SQLite.
- Real Letta App Server: native MemFS write/read/Git-commit receipts, with no
  unsuccessful projection jobs in the exercised fixture.
- Separate Pi dreaming process: exact source citations, new experience, explicit
  human preference, and preference inclusion in the next ordinary agent turn.
- Pi `schedule_control` tool creating a task, queued execution in a fresh ordinary
  Pi session with personalization, a saved result, and update/pause/resume/delete.
- Native Pi MCP connection to OpenKnowledge, with 19 tools discovered (13 configured
  for direct exposure; remaining tools stay hidden).
- Graphiti/Neo4j index initialization and a real 384-dimensional vector from the
  pinned CPU MiniLM embedding revision.
- Pinned specialist executables checked inside Linux containers.

Reproduce the automated checks with `./agent check`. Run
`sh scripts/smoke-compose.sh` for the Compose protocol test. It uses the distinct
`agent-smoke` project with fake keys, then deletes only that project's synthetic
containers and volumes. It needs network access to download build dependencies.

## Repairs captured in code

1. Use a current pinned pip and the CPU torch wheel. The original CPU-index-only
   install could not resolve a build dependency for typing extensions.
2. Keep the graph dependency layer separate from source edits and pin the resolved
   Python versions in `requirements-graph.lock`.
3. Explicitly run the pinned Claude package's installer after `npm ci --ignore-scripts`.
   Without it the npm launcher was a placeholder, producing an executable-format
   error on Linux ARM64.
4. Pass OpenKnowledge's `--external-url http://knowledge:8766`. Its project-local
   configuration file does not activate this project-scoped setting; the explicit
   flag adds the internal Docker hostname to the host allowlist. The port remains
   unpublished on the host.

## Qualification still required with your endpoint

External primary-model behavior, Claude/Codex coding operations and Perplexity
research were not called with real account credentials for the initial extraction.
The later [fresh deployment evaluation](capability-baseline.md) exercised all four
with configured routes; other endpoints still require their own qualification.
The smoke fixture establishes protocol wiring, not model reasoning quality.
Graph extraction and Letta model-based synthesis need live backend qualification;
native Letta file projection and local graph/embedding infrastructure were exercised.

Graphiti's repeated index setup emitted Neo4j `EquivalentSchemaRuleAlreadyExists`
diagnostics while still completing. This was not a failed initialization; graph
semantic completeness remains model-dependent. The source adapter retains its
existing extraction consistency checks and retry behavior.

No x86_64 container run, reboot soak, production throughput benchmark, subscription
OAuth flow or model-weight training was performed. The images select matching
platform packages; x86_64 execution should be tested on the target architecture.
Scheduled reflection is bounded and may miss older/longer context. Archive is
reversible active-store maintenance, not deletion of logs, backups or history.

## Optional workbench: local live check

The separate owner lab was exercised with the configured live endpoint and
Zellij 0.44.3. All eleven terminal panes rendered without exiting. A multiline
bracketed paste did not submit until Enter; the resulting turn used `read` on a
known fixture and reported both color/value pairs correctly. The UI observed
the unsettled run, its tool result, and its final answer. The memory fallback
catalog, reflection receipts, task receipts and all four service probes loaded.

Stopping and restarting only `workbench` left all five core container IDs unchanged,
and the agent health endpoint remained available while the sidecar was stopped.
Compose validation confirmed read-only state mounts, a read-only root filesystem,
no Docker socket, and a loopback-only port. Private test receipts are under
`private/workbench/`; they are not part of the repository. This checks the local
workbench integration, not long-duration reliability or specialist continuity.

## Persistent identity: local live check

The seeded identity matched the repository file by SHA-256, had mode 0600, and
was included before operating instructions in Pi's generated appended prompt.
Container restart preserved it. A deliberately revised identity and its previous
version survived subsequent container recreation. The live Develop shell reattached
as `node` in `/workspace` after recreation.

Fresh-session introductions exposed adherence limits: the first retained Pi's
coding-agent emphasis; the broader-role revision adopted personal-assistant
language but used the backend model's name and exceeded the requested word limit.
These are recorded failures, not evidence of complete identity adherence. Private
receipts are in `private/identity-live-check*.json`; the prompt and deterministic
persistence tests are committed-source candidates. Full behavioral qualification
and long-duration continuity remain open.

On 2026-10-17 the owner named the agent Bilbo. The source seed and saved identity
were updated deliberately, with the preceding version retained by hash. After
recreation, source, image, and saved identity hashes matched; permissions remained
0600 and the generated prompt included the identity. A fresh session introduced
itself as Bilbo without the test question supplying that name. It still emphasized
coding and returned three sentences when asked for one or two. This qualifies the
name in that response, while role breadth and instruction adherence remain open.
The private receipt is `private/identity-bilbo-check.json`. All 49 Python tests
passed; TypeScript was checked with the image's pinned compiler because host
development dependencies were absent.

## Portable terminal profiles: local validation

The 2026-10-17 launcher/profile changes passed 51 Python tests. Tests execute the
real shell launcher from a relocated checkout containing spaces, apostrophes and
shell metacharacters; verify working directory and argument forwarding; and check
stable profile updates, distinct checkout identities, owner-only file permissions,
and preservation of unrelated profiles. Shell syntax checks cover both the generic
launcher and its compatibility wrapper. The local iTerm Dynamic Profile was
installed using the generated checkout path. This does not qualify remote SSH
deployment. The generic launcher also attached to the live Zellij workspace in a
temporary terminal; detaching exited that client while leaving the workspace
running. Opening the installed profile through iTerm's menu remains a manual check.

## Workspace lifecycle recovery: local validation

An owner-reported failure showed a stale Develop shell with a Docker `unexpected
EOF`, an interrupted trace pane, and a missing Cockpit tab while all six services
were healthy. The launcher now restores missing standard views and exited managed
panes before attachment. Live recovery restored five tabs and 11 running terminal
panes; Conversation reported LIVE and Develop returned to the agent's `/workspace`
shell. Every core/sidecar container ID was unchanged. This identifies the terminal
failure, not the underlying reason for the earlier Docker connection loss.

Startup regression tests increased the Python suite to 56 passing tests. They cover
ready-service reuse, stopped/missing core recovery, unavailable Docker, invalid
configuration, tab ordering, and preservation of live/unrelated pane commands.
TypeScript checks using the image's pinned compiler, shell syntax, and Compose
validation passed. A separate six-service Compose fixture exercised initial startup,
partial stop, full stop, and ready-state reuse with actual Docker operations;
recovery preserved container IDs and teardown removed the fixture. Its containers
were lightweight stand-ins, not another production/model deployment. No model
requests were needed or replayed. Private receipts are
`private/workspace-recovery-integration.json` and `private/workspace-live-recovery.json`.

## Interrogation attachment and discovery

The Python suite now has 64 passing tests, including strict sidecar attachment,
refusal to recover missing/stopped/unhealthy core services, no credential bootstrap,
noninteractive preparation, discovery, exact target selection and original Compose
configuration reuse. Compose, shell syntax and the image's TypeScript checks pass.

An attachment to the live lab preserved all container IDs, start times, restart
counts, mounts and the `.env` hash; its authenticated snapshot remained available.
A separate lightweight Docker fixture verified initial sidecar creation, ready
reuse, sidecar stop/start, a persistent volume sentinel and refusal to start a
stopped core. The fixture and its volume were removed; no model calls were made.
Private receipts are `private/interrogation-live-check.json` and
`private/interrogation-lifecycle-check.json`.

A real zsh terminal completed the running `agent-lab` name with Tab, including
after `--prepare`, and its numbered picker selected that project successfully.
The completion source is enabled in the local host's `.zshrc`; the Claude skill
is installed in the checkout and maintained canonically in `pi-os-docs`.
Skill structure and documentation links were checked. Fresh model-backed sandbox
provisioning through the skill and Claude's slash-command execution remain separate
acceptance checks; the lifecycle fixture does not qualify those workflows.


## Guarded backend switch helper, 2026-10-17

The full Python suite passes 79 tests. Nine new focused tests cover profile fields,
no-op behavior, configuration drift, failed preflight, failed recreation receipts,
scoped Compose calls, retained backups and actual cross-process ordinary/specialist
locks. History verification permits append-only continuation while detecting
missing or rewritten old content.

An isolated two-service Docker fixture with a synthetic local gateway exercised
catalog access, a no-op, real agent recreation, identity/session persistence,
unchanged auxiliary container IDs and a guarded switch back. It used no external
model, and its containers and volume were removed. Reproduce with
`python3 tests/check_backend_docker.py --image YOUR_INSTALLED_RUNTIME_IMAGE`.

Live Bilbo catalog access, a Qwen compatibility response and selecting the current
Qwen profile were checked. The no-op made no provider request and preserved every
container ID; the separate text probe completed in 1.074 seconds. The earlier
real Qwen deployment and fresh/resumed behavioral smoke tests are recorded in
[model backends](model-backends.md). The Docker fixture establishes lifecycle
behavior; it does not qualify every provider's reasoning or tool behavior.

## Milestone 1: independent evaluation, 2026-10-17

Evaluator source `29d10d30a5bb21836260d044d064d083035b2643` passed 91 Python tests, pinned
TypeScript, shell syntax and Compose checks. Eight live Qwen turns produced six
verified outcomes and two reproducible stale-recall failures. Runtime source
remained `3f32b3f53a42289f1bf356d192e5fce982be7876`; no runtime deployment or
prompt change was part of this batch. See the [development journal](development-journal.md)
for scenario counts, attribution, limits and exact code evidence, and the
[evaluation guide](evaluation.md) to reproduce the suite.

## Mac voice integration — 2026-10-15

- 35 existing Python checks plus 13 direct voice/API integration checks passed.
- TypeScript checks and Compose configuration validation passed.
- Native app built and ad-hoc signature verified with the installed macOS 26.5 SDK.
- Native audio queue rendered 138,240 samples exactly, with no underruns; shortcut
  registration/delivery/persistence and final-only dictation state checks passed.
- The app's own synthetic conversation window was rendered and visually inspected.
- Live check against the configured backend generated a 3.92-second
  Qwen3-TTS reply in 9 audio chunks. The backend completed in
  2.00 seconds; cold voice preparation took
  16.97 seconds to its first chunk. This is one
  local measurement, not a latency guarantee.
- Installed the separate Agent Voice app and loaded the client token into Keychain,
  with no token in settings.json. Existing OS Voice weights are reused.

No microphone was recorded for these checks. Microphone consent and hands-on
voice quality remain user checks. The live sample and receipts stay in ignored
`test-results/voice-live`; no credentials or conversation data are committed.
