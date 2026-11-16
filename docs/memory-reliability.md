# Memory scope and freshness

Milestone 2 introduces a cooperative runtime contract around journal recall.
The journal is authoritative. Stored assistant answers, compaction summaries,
Letta synthesis and graph facts cannot establish that a record is current.

## Select a memory project

```sh
./agent ask --session-id research --memory-project research 'Recall our current decision.'
./agent chat --session-id research --memory-project research
```

The API accepts `memory_project` alongside `message` and `session_id`. The current
owner prompt also supports the convenience phrase `memory project NAME`; multiple
different declarations are rejected unless an explicit API/CLI project selects the
scope. Only current prompt text is scanned, never retrieved/tool content. This
convenience syntax is not an authorization parser for quoted untrusted material;
use the structured field for automation and documents containing such phrases.

Scope is stored as session metadata and survives reopening and compaction. A later
explicit selection can change it. Ordinary file-only conversations do not acquire
extra memory calls. First use of the default memory project binds it; another
namespace requires explicit owner selection. Scope is a correctness guard, not a
security boundary against an owner with the same shell or memory service token.

## What the runtime checks

- A bound conversation must retrieve its project before presenting an answer.
  Supported Chat Completions/Anthropic tool payloads request `memory_recall`
  explicitly and restrict the memory tools' project argument to the selected scope.
  Wrong-scope calls are rejected with the exact allowed project, never silently
  redirected. Final-message validation also applies if a provider ignores it.
- Old memory tool bodies are omitted from active model context. Saved transcripts
  remain unchanged. Current-turn results retain their source IDs and revisions.
- SQLite revisions advance transactionally on record changes. Recall returns the
  revision, record generation and content digest from one snapshot. Scoped writes
  include the expected revision and fail if another writer changed that project.
- Explicit corrections require `supersedes`; its target must still be active in
  the same project. New records retain that relationship and include it in the
  idempotency digest. Replaying a legacy correction key may therefore be rejected
  for review instead of silently reinterpreted. Successful writes invalidate the turn's recall receipt and
  require another read before completion.
- Before releasing a completed answer, the guard rechecks the project revision.
  It validates structured `record_id`/`result` answers and rejects known historical
  memory citations absent from the current recall, except replaced IDs reported by
  a successful correction in this same turn. This is not general verification
  of every factual claim in free-form prose.
- Failed validation replaces finalized text with an explicit unverified response.
  At most one continuation is allowed and it permits only `memory_recall`.
  Two unsuccessful recall attempts exhaust that read's budget. No state-changing
  task or whole API request is automatically replayed.

The API includes a `memory_validation` receipt when the guard evaluates a final
answer. `fresh_evidence` means current retrieval and the checks above passed; it
must not be relabeled universal task verification. Raw streaming deltas may still
contain an unvalidated draft before finalized-message replacement. Native clients
must treat finalized text and receipts as the acceptance boundary.

## Derived services and bounded context

Journal reads use bounded candidate/result counts and a 48,000-byte record budget.
A response marks `bounded` if the candidate window or byte budget omitted evidence;
an empty bounded result does not prove absence. Clients should narrow the query.

Graph and Letta failures return warnings with usable journal results. Slow derived
retrieval is bounded; if the project changes while it runs, derived content is
omitted and the journal snapshot refreshed. Incomplete projection status stays
visible. These mechanisms do not repair every model-dependent graph extraction.
The timeout bounds the caller's wait; it does not establish cancellation of any
provider work already in flight. A timed-out synthesis is not automatically replayed.

Requested Letta-backed synthesis reads current native MemFS projections, checking
their IDs, generations, digests and content against the journal snapshot. It sends
at most 12,000 bytes of evidence to one tool-free model call, with no history or
automatic retry and at most 2,048 output tokens. `letta_evidence` reports citations,
usage and time. Citation IDs and exact source quotes are checked; free-form
entailment is not verified. Missing/stale projections and incomplete responses
fail visibly with journal fallback.

This preserves Letta storage but bypasses its general agent loop for synthesis.
The pinned Letta Code 0.34.10 compatibility handler does not apply request-level
tool or turn limits; client disconnection does not cancel its turn. The former
path incurred roughly 25–26k input tokens for small requests and repeated
compaction. The legacy agent endpoint remains available for diagnostics.

`GRAPH_LLM_MODEL` optionally selects extraction's model on the existing auxiliary
endpoint, inheriting its credentials and compatibility settings. Qualify these
settings for each chosen model. An empty value retains `LLM_MODEL`. Conversational
and synthesis models are unchanged. Successful indexing does not establish
semantic completeness.

A failed Letta startup or stopped child leaves the journal HTTP
service running and exposes its degraded status through authenticated health.
`running` describes its process, not successful model inference. Restart the
selected memory service after addressing failed setup; no automatic setup replay
or model switch is performed.

## Qualification

Run `./agent check` with installed dependencies. It includes Python journal/API
regressions and compiled TypeScript guard behavior tests. Keep the Milestone 1
suite unchanged for the before/after comparison:

```sh
./agent evaluate run --root /absolute/path/to/sandbox --project COMPOSE_NAME --follow
```

The [development journal](development-journal.md) records what has actually passed,
including exact source revisions. Restart, real compaction and auxiliary provider
behavior must be tested on the chosen deployment; mocked hooks alone do not qualify
those integrations. Keep raw sessions, receipts, backups and model responses private.

For synthetic relationship, negation, isolation, correction and deletion checks:

```sh
python3 tests/check_auxiliary_live.py --root /absolute/path/to/sandbox \
  --project COMPOSE_NAME --deployed
```

This uses the installed API and projection worker. Without `--deployed`, it tests
candidate synthesis and direct graph adapters; optional `--graph-model` compares
a model without changing deployment settings. Direct-adapter trials do not
establish normal worker operation.

For the extra live acceptance tests, explicitly authorize the selected sandbox's
brief agent restart and memory outage, then run:

```sh
python3 tests/check_memory_live.py --root /absolute/path/to/sandbox \
  --project COMPOSE_NAME --follow --lifecycle
```

Without `--lifecycle`, restart, compaction and outage cases are omitted. The script
keeps unique synthetic evidence and stops on failure without replaying requests.
It always restarts the selected memory container after its deliberate outage.
The compaction child uses temporary settings to lower its retained-context budget;
persistent agent settings are not changed. Auxiliary synthesis details are reported
separately from authoritative journal availability.

To test pinned Pi integration without a real model or running sandbox state:

```sh
python3 tests/check_memory_docker.py --image YOUR_INSTALLED_RUNTIME_IMAGE
```

This creates a disposable, network-disabled container with source mounted read-only,
runs compiled guard tests and a local streaming-provider fixture, then removes it.
