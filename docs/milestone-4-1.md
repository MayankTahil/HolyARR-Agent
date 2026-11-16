# Milestone 4.1: investigate and harden the existing architecture

Planning edition: 2026-10-17. Status: **planned; source/evidence review completed**.
This is one minor milestone before Milestone 5, delivered in the stages below.
This document proposes changes; it does not claim new runtime behavior or testing.

The goal is reliable, economical progress recording under normal work, outages
and approaching capacity. Each change needs evidence of a general failure mode,
an owning module and a measurable result. A valid investigation can conclude
that a fixture needs repair, existing behavior is sufficient, or more evidence is
needed. Additional services and abstractions are not measures of progress.

## Starting evidence

Source/journal baseline: `6eeffe4db99106fe0cdda38de3de293a29268174`.
Tested agent/dreamer and M4 checker: `a3094cde1b8ad87d1248d26d8f98bd66fbf4bd9c`.
Memory and workbench retain their separate editions in the [journal](development-journal.md).
M4 passed 29 live assertions, 137 Python tests and all eight original baseline
cases. Its retained failures remain evidence, not cases to delete after a pass.

Selected existing trace receipts give this accounting; no new inference was run:

| Phase | Assistant responses | Input tokens | Tool calls | Tool errors |
| --- | ---: | ---: | ---: | ---: |
| Setup | 5 | 42,172 | 4 | 1 |
| First report | 11 | 103,853 | 10 | 1 |
| Unchanged input | 8 | 74,194 | 7 | 0 |
| Changed input | 9 | 84,758 | 8 | 0 |
| Deliberate interruption | 8 | 68,062 | 7 | 4 |
| Total | 41 | 373,039 | 36 | 6 |

Output totaled 6,834 tokens. The collector reported zero cache-read tokens;
provider billing/cache behavior is not independently established. Input totals
include repeated context across requests. These are parent-model receipts only,
not a measured price or total including auxiliary/delegate inference. The
interruption experiment is not representative of normal task cost.

## Architecture direction

Keep the current ownership boundaries unless investigation demonstrates a reason
to change them. Modularity means explicit contracts and replaceable implementations;
it does not require a service for each responsibility.

| Responsibility | Current owner / evidence | Direction for 4.1 |
| --- | --- | --- |
| Goal transitions, revision/key validation, review and inbox rules | [goals.py](../src/agent_runtime/goals.py) | One domain policy; thin clients must not redefine it. |
| Admission, durable dispatch, recovery and transaction ownership | [tasks.py](../src/agent_runtime/tasks.py) | Retain one serialized scheduler/state transaction. No second queue or competing writer. |
| HTTP classification and model-facing calls | [http.py](../src/agent_runtime/http.py), [services.ts](../pi/extensions/services.ts) | Small explicit error/receipt contracts; adapters format results and obey policy. |
| Model process, session context and provider configuration | [turns.py](../src/agent_runtime/turns.py), [configure.py](../src/agent_runtime/configure.py) | Measure requests and context before changing defaults. Keep provider-specific behavior here or in its existing adapter. |
| Recall and reference information | [memory contract](memory-reliability.md), [architecture](architecture.md) | Preserve journal authority, separate knowledge and replaceable derived indexes. |
| Diagnostics and independent grading | [snapshot.py](../src/agent_workbench/snapshot.py), [evaluation](evaluation.md) | Observers report evidence; they do not become required runtime components or grant completion. |

The scheduler currently combines prompt assembly, HTTP invocation and durable
coordination. A small local extraction is appropriate only if the selected change
needs it and tests can exercise the boundary. Do not introduce a generic storage,
workflow or retry framework speculatively. JSON state remains acceptable within
its measured envelope; storage migration needs evidence about size, write latency,
recovery and transactional requirements before choosing an alternative.

## Findings and proposed investigations

The first-person stories below illustrate behavior in plain language. They are
examples, not transcripts or access to private model reasoning.

### 1. A connection failure leaves execution uncertain

**ELI5, in Bilbo's voice:** “I was checking your report when the phone connection
went dead. I cannot use the dropped call to tell whether my work finished. I keep
the original ticket, show what I can prove, and wait for inspection before doing
anything that could happen twice.”

One M4 trial ended with a terminated model response, three connection errors and
an HTTP 502 scheduler receipt. Inspection found only input reads and the old
artifact. The goal correctly blocked. The root cause at the provider is unknown.

Investigate the existing Pi retry events, process deadline, API response and
scheduler receipt together. Distinguish proven rejection before dispatch, rejected
validation, a lost checkpoint acknowledgement, and uncertain task execution.
An HTTP code alone must not imply that no side effect happened.

Propose small, sanitized machine-readable failure categories at the existing
service boundary where evidence supports them. Preserve private run/session links
for diagnosis. Preserve legacy error text for callers where needed. Do not put
provider strings or tokens into public error bodies, or use text matching as the
authority for retrying work. A shorter timeout or a new model is not an established
repair for this observation.

Acceptance: inject failure before dispatch and after a recorded effect; keep the
outcomes distinct across restart. Uncertain work stays inspectable and cannot
execute again under a fresh key. A lost checkpoint response is reconciled against
the same key/content; it never causes the enclosing task to be replayed.

### 2. Outage guidance and the test fixture disagree

**ELI5, in Bilbo's voice:** “I finished writing the note, but the desk where I file
progress was closed. One instruction said to finish; another said to keep filing
my progress. I should report that the desk is unavailable and keep my ticket,
instead of asking the closed desk the same question repeatedly.”

Four errors in the successful interruption trial were checkpoint calls while
dreamer was deliberately stopped. [Task prompt assembly](../src/agent_runtime/tasks.py)
requires a checkpoint, while the [fixture](../tests/check_goals_live.py) says not
to checkpoint. This confound must be separated from actual recovery behavior.

First version a fixture with a coherent goal protocol and explicit outage
expectations. Run the baseline and candidate against that same edition. Distinguish
a fixable malformed request from an unreachable service: correcting fields cannot
repair an outage. Prefer one bounded recovery policy shared by the relevant
adapter and runtime instructions, rather than another global prompt paragraph.

Proposed default: after scheduler unavailability, stop repeated checkpoint writes
for that turn and explicitly retain unresolved progress. Permit a bounded read-only
status check when reachable; further mutation needs a proven identical request or
operator reconciliation as appropriate. Inspect SDK retries separately so an outer
retry does not multiply them. This must not add automatic task replay or a second
durable outbox in the main agent.

Acceptance: a corrected fixture retains exactly one marker effect, bounded
checkpoint attempts and a truthful unavailable/unknown result. Recovery uses the
original receipt and cannot convert availability into verified completion.

### 3. Correct progress can still be submitted in the wrong shape

**ELI5, in Bilbo's voice:** “I filled in the right report but put its ticket number
in the wrong box. The clerk rejected it. A clearer form should supply the details
the system already knows, and tell me all the missing pieces before I submit it.”

Two malformed goal calls recovered in the final trial: a missing goal ID and a
request key placed inside the checkpoint as well as at the top level. The current
tool presents several actions with conditionally required fields. Prompt guidance
helps but is not a substitute for a usable contract.

Compare a concise existing schema/call-template repair with a narrow contextual
checkpoint helper. Only introduce the helper if unfamiliar cases show a benefit.
Any context binding must come from the actual scheduled run, validate its goal and
revision, and reject conflicting arguments. Never infer a target from “latest” or
silently overwrite a stale revision. Server validation remains authoritative;
check TypeScript/Python contract agreement with behavioral fixtures.

Acceptance: initial, quiet, changed and multi-checkpoint steps; a deliberately
stale revision; wrong goal/run binding; key/content conflicts; and ordinary manual
goal controls. Successful retries produce one receipt. Validation failures leave
state unchanged. Measure avoidable correction calls as well as final success.

### 4. A correct artifact hid a missing progress receipt

**ELI5, in Bilbo's voice:** “Today's report was identical to yesterday's, so I
reused yesterday's progress label. The report looked right, but there was no
record that I checked it today. I now need a new check-in ticket while keeping
quiet because there is no news.”

This M4 failure is repaired. Trace review found that the original 28 assertions
did not verify the quiet run's own checkpoint; the strengthened 29th assertion
does. Treat it as a regression guard, not a reason to redesign goals again.

Add unfamiliar cases when changing the interface: unchanged data with a different
run, changed data under the same goal, restart between attempts, and a receipt
lost after commit. Independently check artifact, progress, review and delivery as
separate facts. Preserve the frozen M1 checker; keep the old M4 edition available
and compare baseline/candidate on any new 4.1 checker edition.

Acceptance: the quiet run owns a new saved checkpoint and produces no inbox signal;
changing checkpoint content under an existing key is rejected without mutation.

### 5. The progress notebook eventually fills up

**ELI5, in Bilbo's voice:** “My notebook has 50 progress pages for one goal. Those
pages also stop me from doing old work twice. I should tell you when space is
running out and avoid starting work I cannot record. Later we can archive old
pages while keeping a reliable index of the work already done.”

Limits currently include 50 goals, 50 checkpoints per goal, 500 goal runs, 200
notices, 50 task definitions and 32 queued runs. Retained task tombstones also use
capacity. The [goal/task code](../src/agent_runtime/tasks.py) enforces limits in
different operations; it does not expose one capacity report or reserve a final
checkpoint slot when dispatching a run. Limits are not a complete storage-size
budget: saved answers, contexts and history also consume bytes.

First test boundary conditions in disposable state, including concurrent host
checkpointing and a running task. Expose used/limit/remaining values and warnings
from the owner of each limit, with CLI/sidecar views reading the same contract.
Warn before exhaustion and retain explicit errors at exhaustion. Investigate
admission checks so known insufficient capacity blocks new work before effects.
Do not claim a reservation guarantee from a non-atomic preflight check; if evidence
requires reservation, design it within the existing state transaction and review
the schema/recovery implications before implementation.

Automatic deletion and a storage migration are deferred. Produce an archival
design covering terminal versus active/uncertain state, evidence export, retained
deduplication tombstones, restoration and cross-version rollback. Raising a limit
alone is not an archival strategy. Broader unattended schedules remain gated on
adequate capacity/retention for their intended duration.

Acceptance: empty, near-full and full state; concurrent updates; crash/restart;
accurate capacity reporting; no lost evidence or newly permitted duplicate action.
Capacity warnings must not consume the last inbox capacity they warn about.

### 6. Small tasks carry a large amount of context

**ELI5, in Bilbo's voice:** “Each time I use a tool, I carry my folder back to the
assistant helping me. Even a small report can involve many trips. We should count
the trips and which pages matter, then carry fewer unnecessary pages while keeping
my instructions and evidence available.”

The 373,039-token total spans 41 assistant responses, not one giant prompt. The
quiet run alone used 74,194 input tokens without tool errors. Error repair is
therefore not the only possible cost. [Goal get](../src/agent_runtime/goals.py)
returns retained checkpoints and runs, including saved run context; this can grow
over time. [Configuration](../src/agent_runtime/configure.py) also sets placeholder
model prices to zero, so a reported zero cost is not evidence of free inference.

Profile fixed instructions/tool schemas, loaded skills, retrieved evidence, tool
result growth, request count and retry/repair separately. Verify event accounting;
report provider token/cache fields separately from byte estimates when exact
component tokenization is unavailable. No hidden reasoning or raw credential
logging is required. Keep synthetic/profile evidence private.

Choose one measured intervention first: compact model-facing goal summaries with
explicit history access, less duplicated context, or fewer unnecessary tool round
trips. A compact view must retain current revision, run/checkpoint IDs, uncertainty
and evidence references, and make omitted history discoverable. Preserve operator
inspection and old API behavior through explicit versioning/options. Keep memory
freshness guards, authorization and outcome checks intact. Dynamic tool loading or
provider caching changes require actual compatibility evidence before adoption.

Acceptance: predeclare the case set and measurement rule before changing the
candidate. Start with three matched pairs for a selected normal and quiet workflow,
using fresh independent state, fixed backend/settings and the same checker. Budget
the model requests before running; report median/range, correctness, latency,
input/output/cache counts and errors, with interrupted trials separate. Adopt an
optimization only with demonstrated benefit and unchanged required outcomes. If
the sample is inconclusive, retain the baseline and report that result.

## Delivery stages and architecture checkpoints

| Stage | Deliverable | Gate before continuing |
| --- | --- | --- |
| A. Establish causes | Reproduction matrix, request/cost baseline and fixture correction proposal | Review ownership and distinguish runtime, model, provider and checker faults. Agree success criteria before candidate changes. |
| B. Harden progress handling | The smallest supported error/interface change, with focused contract tests | Review retry ownership, state writes, compatibility and prompt additions. Remove superseded workarounds. |
| C. Expose capacity | Unified readout, tested exhaustion/admission behavior and archival design | Review transaction boundaries; any reservation/schema change needs migration and rollback evidence. |
| D. Optimize measured cost | One evaluated context/call improvement, or a documented decision to retain the baseline | Review quality/cost tradeoff; avoid tuning only to the synthetic report. |
| E. Qualify and hand off | Versioned live evidence, journal, updated operations skill and source save point | Review the whole dependency/state map, regressions and remaining debt before Milestone 5. |

Use the [maintainer architecture checkpoints](maintenance.md#architecture-checkpoints)
at milestone entry, before changing a shared contract/state boundary, and at close.
Record retain/change/defer decisions with evidence, ownership, tradeoff, rollback
and a trigger to revisit. Small local fixes need short notes; avoid a parallel
architecture bureaucracy or an ADR for every validation message.

4.1 closes when its failure behavior, quiet progress and capacity cases pass;
the efficiency investigation has a measured adopt/retain decision; the eight
unchanged baseline cases and applicable M4 contracts pass; and source/runtime/
checker revisions plus compatibility/rollback limits are recorded. Use relevant
Python, pinned TypeScript/Pi and image/Compose checks for actual implementation
changes. Live model evidence is required for any claimed behavioral improvement.

Retain local inbox delivery and host-reviewed completion as deliberate boundaries.
External notification delivery, general semantic verification, automatic archival,
new memory frameworks, weight training and multi-year qualification remain separate
work. Milestone 5 should consume these contracts and independently verified outcomes,
rather than teach dreaming to compensate for unresolved runtime faults. Muse is
optional; no stage depends on access to it.
