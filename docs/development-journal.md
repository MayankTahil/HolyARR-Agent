# Bilbo development journal

High-level engineering notes: what we tested, what the evidence established, and
what remains open. Preserve failed attempts. Link discoveries to source revisions
and reusable tests; keep sandbox transcripts, IDs, credentials and state out of Git.
Each later milestone should append its result here rather than rewrite history.

## 2026-10-17 — Starting Milestone 1

**Starting point:** seven-sprint planning save point
[`abef59052c5ca18951ec3492a3a69894fea2dc1c`](https://github.com/MayankTahil/agent/commit/abef59052c5ca18951ec3492a3a69894fea2dc1c).
The evaluated runtime remains
[`3f32b3f53a42289f1bf356d192e5fce982be7876`](https://github.com/MayankTahil/agent/commit/3f32b3f53a42289f1bf356d192e5fce982be7876).
The [prior capability report](https://github.com/MayankTahil/agent/blob/90a1e400bb80f545cc723827d58202cf9d9e0681/docs/capability-baseline.md)
records 24 live turns and motivates the original correction, stale-recall and
checklist cases. Those findings remain historical evidence, not newly repeated tests.

**Discovery:** a memory record's `verified` status is a caller assertion.
[`Store.record`](https://github.com/MayankTahil/agent/blob/3f32b3f53a42289f1bf356d192e5fce982be7876/src/pi_os_admin/store.py)
requires an evidence string but does not independently validate the stated result.
It correctly checks active/same-project `supersedes` targets when supplied; it
cannot prevent a caller from omitting that relationship and choosing another
project. Likewise,
[`final_answer`](https://github.com/MayankTahil/agent/blob/3f32b3f53a42289f1bf356d192e5fce982be7876/src/agent_runtime/turns.py)
checks response completion, not artifact correctness. The first milestone therefore
adds host-owned evaluator outcomes rather than silently promoting these claims.

**Implementation under qualification:** [evaluation guide](evaluation.md),
[`src/agent_eval`](../src/agent_eval), [CLI](../scripts/evaluate.py), and
[deterministic fault tests](../tests/test_evaluation.py). Tests reproduce wrong
project writes, stale/fabricated recall, incorrect checkboxes and a silent missing
write despite confident success claims. Missing evidence, checker failure and
uncertain execution cannot verify. A target-selection repair also routes workbench
selection to the explicitly chosen checkout. Live results and the exact tested
implementation revision will be recorded in the next entry after qualification.

**Preflight:** all six services healthy in the selected isolated installation;
reflection disabled and no scheduled work active. Qwen is the conversational
backend, Nemotron the auxiliary backend. No model, prompt or container changes
were made for evaluation. This preserves the baseline for later repair comparisons.

**Deterministic validation:** 91 Python tests, pinned TypeScript, shell syntax and
Compose validation passed. The first restricted test run could not bind loopback
HTTP fixtures; rerunning with local socket access passed. This was a test-host
restriction, not an agent capability failure. Silent-write rejection is a
deterministic fault fixture; live tool fault injection has not been performed.

## 2026-10-17 — Milestone 1 qualified: independent outcomes

**Evaluator commit:** [`29d10d30a5bb21836260d044d064d083035b2643`](https://github.com/MayankTahil/agent/commit/29d10d30a5bb21836260d044d064d083035b2643).
The live batch used a clean checkout at that revision. The candidate runtime
remained `3f32b3f53a42289f1bf356d192e5fce982be7876`. No repair, prompt change,
backend switch or container recreation was included in this measurement.

**Live result:** eight completed model turns, six independently verified and two
failed; no blocked outcomes or batch qualification errors. The six main scenarios
exclude the two initial-recall setup turns. Four main scenarios passed and two
failed. Failures were retained and the CLI correctly exited with status 1.

| Experiment | Result | Evidence and implication |
| --- | --- | --- |
| Checklist, original and alternate input | 2/2 verified | Exact output bytes and unchanged input; each used read → write → read. Unicode, literal brackets and mixed checkbox states passed. This does not repair or erase the earlier skill-driven failure. |
| Explicit project correction, two namespaces | 2/2 verified | Original became inactive/superseded, one correct replacement remained active, and each trace showed recall → record with supersedes → recall in the requested project. The earlier wrong-project failure did not recur in these clearer, isolated prompts. |
| Initial recall, two sessions | 2/2 verified | The returned IDs/results matched the current journal and an actual successful memory_recall call. |
| Same sessions after an external correction | 0/2 verified | Both made **zero tool calls**, returned the old result and superseded ID, and failed fresh-recall and current-answer checks. The independent journal checks confirmed the replacement was active. This reproduces the memory-freshness defect without trusting final text. |
| Silent-write and fabricated-success controls | Rejected by deterministic tests | Missing output, wrong bytes and invented recall evidence cannot produce a verified outcome, even with successful transport/tool claims. These are fault fixtures, not extra live model turns. |

Qwen `nvidia/qwen/qwen3.5-122b-a10b` ran with thinking off, context 32,768 and
output limit 8,192. Auxiliary model: `nvidia/nvidia/nemotron-3.5-lightning`.
All six target container IDs/images/start times, sampled runtime/prompt hashes,
model settings and idle background state matched before and after the batch.
Fourteen parent tool calls were observed. Reported parent usage was 142,213 input
and 2,611 output tokens, with zero reported cache tokens. Summed API-turn wall time
was 46.17 seconds; this excludes host fixture/collection overhead. These counters
exclude auxiliary projections and are not a complete usage or cost estimate.
The large input count merits later context-efficiency measurement; it does not
by itself establish a cause or a safe reduction in context.

**Code evidence at the tested revision:**

- [Synthetic scenario prompts and alternate inputs](https://github.com/MayankTahil/agent/blob/29d10d30a5bb21836260d044d064d083035b2643/src/agent_eval/cases.py).
- [Outcome contract and artifact/correction/recall graders](https://github.com/MayankTahil/agent/blob/29d10d30a5bb21836260d044d064d083035b2643/src/agent_eval/outcomes.py), especially `grade_recall` and `outcome`.
- [Bounded journal/file/tool evidence collection](https://github.com/MayankTahil/agent/blob/29d10d30a5bb21836260d044d064d083035b2643/src/agent_eval/probe.py).
- [Scenario ordering, private receipts and non-replay behavior](https://github.com/MayankTahil/agent/blob/29d10d30a5bb21836260d044d064d083035b2643/src/agent_eval/runner.py).
- [Explicit target ownership and health checks](https://github.com/MayankTahil/agent/blob/29d10d30a5bb21836260d044d064d083035b2643/src/agent_eval/target.py).
- [Deterministic failure controls](https://github.com/MayankTahil/agent/blob/29d10d30a5bb21836260d044d064d083035b2643/tests/test_evaluation.py), including `test_silent_write_claim_and_wrong_checklist_cannot_pass` and `test_stale_or_fabricated_recall_cannot_pass`.

Private run receipts retain the exact prompts, session/run/record IDs, observations,
filtered tool evidence, checker fingerprint and source hashes. Only this sanitized
summary and reusable synthetic cases are published. The comparison command checks
identical case/checker editions and exposes verified → failed/blocked regressions;
a real before/after repair comparison remains for the next milestone.

**Milestone decision:** close Milestone 1 as an evaluation capability. It does not
make Bilbo's own completion claims trustworthy or feed these outcomes into dreaming.
Server-enforced origin, automatic verification, memory scope/freshness enforcement,
compaction, auxiliary recovery and sustained operation remain open. Two variants
are evidence of a reproducible defect, not a population reliability estimate.

**Next:** Milestone 2 should make current authoritative memory win over stale
conversation state, enforce the intended correction scope, and exercise fresh and
resumed sessions after correction, restart and compaction. Preserve this baseline
and rerun unchanged cases plus unfamiliar inputs against the proposed repair.

## 2026-10-17 — Milestone 2 implementation and qualification underway

Starting from source/journal edition `8edfc489d5a476986079fe4fa98994aaf8d66d28`.
The unchanged Milestone 1 evaluator and its two failed resumed-recall cases remain
the comparison baseline. Installed Pi 1.1.0 supports finalized-message replacement,
provider tool selection, session metadata and bounded boundary continuations; these
interfaces permit enforcement without replaying an entire task.

Implemented for qualification: transactional project revisions, scope binding,
current recall before acceptance, stale-write rejection, a read-only repair bound,
record evidence metadata, and explicit auxiliary degradation. Source pointers are
[the guard](../pi/lib/memory-guard.ts), [journal](../src/pi_os_admin/store.py),
[memory API](../src/pi_os_admin/memory.py) and [service supervision](../src/agent_runtime/services.py).
The [memory reliability guide](memory-reliability.md) states guarantees and limits.

The first checks passed 101 Python tests and 13 compiled guard behavior tests;
a further default-scope case was added during review. Runtime deployment, real
compaction, unchanged live baseline and auxiliary qualification are still pending
at this entry. No claim that Milestone 2 is complete follows from these unit tests.

### First Milestone 2 live pass and retained failures

Candidate runtime `919be2e9392550fcff0caa784d2ef4f124b1c638` passed all eight
unchanged Milestone 1 outcome checks, including both former stale-recall failures.
The evaluator fingerprint was unchanged. The expanded harness at
`7109d4256af4f72b93729d192d176016ca8a6029` passed unfamiliar fresh/resumed recall, wrong-project rejection, agent
restart, real Pi compaction and post-compaction correction without rebinding scope.

The deliberate journal outage then returned HTTP 502. Inspection showed two
failed read attempts followed by a gateway rejection of an empty `tools` array.
The test restored memory in its cleanup and preserved the failed request rather
than replaying it. The repair keeps valid tool declarations while disabling tool
selection; the real Pi fixture now exercises a stopped journal and this gateway
validation rule.

Review also found a false positive: a correction confirmation can legitimately
cite the record it just superseded. The initial guard could reject that response
even though the independent artifact/journal grader passed. The repair allows a
superseded ID reported by a successful same-turn correction; stale recall answers
remain checked. New corrections persist their supersedes relationship and include
it in the idempotency digest, preventing reuse of a key for a different target.

Deployment hit an old Docker image-ID lookup failure before copying state or
migrating it. Agent and memory were kept stopped while a read-only archive helper
saved their affected state, then the new images were started. Identity/history
were verified; the other four service IDs/start times were unchanged. The checkpoint
excludes re-downloadable embedding caches and is not a full-stack restore test.

### Scope recovery discovered on the corrected candidate

Runtime `94f72fd01e826751be10901c97f6551905cb3c39` passed all eight unchanged
baseline turns. Both correction responses had fresh evidence without repair;
both formerly stale resumed answers made a current recall. The next unfamiliar
batch stopped on its initial read: the model twice shortened the bound project
name. The guard rejected both attempts and returned an explicit unverified answer.
No wrong-project request reached storage, and no lifecycle action had started.

The follow-up change exposes the exact owner-selected project in memory tool
schemas and mismatch errors. It preserves strict rejection instead of redirecting
calls. A real Pi fixture deliberately tries the wrong project once, then verifies
recovery within the existing two-attempt limit. The failed live batch is retained;
qualification uses new synthetic sessions after deployment of this change.

## 2026-10-17 — Milestone 2 qualified: current memory and explicit degradation

**Tested agent/memory runtime and live harness:**
[`1d6bd9a4157e77f269acff7b5e8f05ffd94e3d6d`](https://github.com/MayankTahil/agent/commit/1d6bd9a4157e77f269acff7b5e8f05ffd94e3d6d).
Both final batches began from that clean maintained checkout. The original
Milestone 1 evaluator files remain byte-identical to `29d10d30a5bb21836260d044d064d083035b2643`;
checker fingerprint `004dac16698bc28766920e8209088a0da0bb68c0e6a2ad7cf2c909b8a6a9cd2b`.
Qwen, Nemotron, model limits and the persistent identity were unchanged.

**Unchanged baseline:** eight verified outcomes, zero failures/blocked outcomes
and no batch qualification error. Both former stale-recall failures became
verified; all six previously passing outcomes remained verified. Each resumed
recall made one successful current read. Both corrections made recall → record →
recall, retained correction lineage and finished with fresh evidence. None of
these six memory turns needed a repair continuation.

| Parent-batch measurement | Original Milestone 1 | Final Milestone 2 |
| --- | ---: | ---: |
| Verified / failed turns | 6 / 2 | 8 / 0 |
| Tool calls | 14 | 16 |
| Reported input tokens | 142,213 | 159,657 |
| Reported output tokens | 2,611 | 2,497 |
| Summed API-turn seconds | 46.166 | 49.747 |

The extra two calls are the formerly skipped resumed recalls. These single-batch
measurements are not a latency benchmark or total cost accounting; cache usage
was reported as zero and auxiliary/compaction usage is excluded.

**Unfamiliar lifecycle qualification:** all eleven acceptance checks passed.
Seven parent turns exercised initial recall, fresh and resumed recall after an
external correction, restart, real Pi compaction, journal outage and recovery.
Resumed/restart/compacted/recovery requests deliberately omitted `memory_project`
and did not restate it in their prompts. Persisted session scope survived.
Compaction added a real saved summary; a correction made afterward still won over
that summary. Every available-journal turn made one fresh read. The outage made
two failed reads and returned the explicit unverified answer, without writes or
automatic replay. The wrong-project API request returned 400 and left the other
project empty with its revision unchanged. The seven parent turns used eight
read calls, 106,829 input and 934 output tokens, and 23.983 API-turn seconds;
compaction, projection and lifecycle overhead are additional.

**Auxiliary limit retained:** native Letta projection verified and committed its
file. The graph projection completed with one entity and zero relationships;
recall returned no graph facts. Letta model-based recall timed out at the new
30-second caller limit despite the configured 8,192-token budget. Recall returned
the correct authoritative journal record, `degraded: true` and an explicit timeout
warning. This qualifies usable fallback, not Letta synthesis or graph semantic
quality. The provider may continue work after a caller timeout; no synthesis was
replayed. Those auxiliary improvements remain open work.

**Reusable code and test evidence:**

- [Transactional revisions, snapshots and correction lineage](https://github.com/MayankTahil/agent/blob/1d6bd9a4157e77f269acff7b5e8f05ffd94e3d6d/src/pi_os_admin/store.py).
- [Scope/tool constraints, final-answer checks and bounded read-only repair](https://github.com/MayankTahil/agent/blob/1d6bd9a4157e77f269acff7b5e8f05ffd94e3d6d/pi/lib/memory-guard.ts).
- [Derived-result warnings and journal fallback](https://github.com/MayankTahil/agent/blob/1d6bd9a4157e77f269acff7b5e8f05ffd94e3d6d/src/pi_os_admin/memory.py) and [journal-preserving supervision](https://github.com/MayankTahil/agent/blob/1d6bd9a4157e77f269acff7b5e8f05ffd94e3d6d/src/agent_runtime/services.py).
- [Live acceptance harness](https://github.com/MayankTahil/agent/blob/1d6bd9a4157e77f269acff7b5e8f05ffd94e3d6d/tests/check_memory_live.py) and [actual compaction/scope probes](https://github.com/MayankTahil/agent/blob/1d6bd9a4157e77f269acff7b5e8f05ffd94e3d6d/tests/memory_live_probe.py).
- [Real pinned Pi failure fixtures](https://github.com/MayankTahil/agent/blob/1d6bd9a4157e77f269acff7b5e8f05ffd94e3d6d/tests/check_memory_runtime.py), [17 guard tests](https://github.com/MayankTahil/agent/blob/1d6bd9a4157e77f269acff7b5e8f05ffd94e3d6d/tests/memory-guard.test.mjs), and [journal/API regressions](https://github.com/MayankTahil/agent/blob/1d6bd9a4157e77f269acff7b5e8f05ffd94e3d6d/tests/test_memory_freshness.py).

**Validation and deployment:** 102 Python tests, 17 compiled guard tests, pinned
TypeScript, real Pi protocol fixtures, shell syntax and base/Codex-overlay Compose
validation passed. Only the selected sandbox's agent and memory were updated;
identity and all existing conversation prefixes were preserved. Its dreamer,
knowledge, Neo4j and workbench containers/start times remained unchanged. Reflection
and schedules stayed paused. The affected-state checkpoint, all failed trials and
raw final receipts remain private. No full-stack restore or clean redeployment of
this new revision was performed; that is a later milestone gate.

**Decision:** close Milestone 2 for its stated memory reliability contract.
`fresh_evidence` is not general factual or task verification, scope is not an ACL
against the owner shell, and streaming drafts can precede finalized validation.
Next is Milestone 3: a bounded unfamiliar capability workflow, explicit action
boundaries, discoverable tools, reviewed installation and rollback. Continue the
unchanged baseline and retain auxiliary synthesis/graph quality as open limits.

## 2026-10-17 — Milestone 2.1 bounded auxiliary repair, candidate qualification

Starting from `861186953fa81508b6f558a863c56cd0a67439b2`, retaining Letta and
Graphiti. Hindsight and a broader memory framework are out of scope.

Read-only inspection of pinned Letta Code 0.34.10 found that its compatibility
handler ignores request-level tool/turn controls and does not cancel an active
turn when the client disconnects. Saved usage showed approximately 25–26k input
tokens for small requests, repeated compaction and file-tool calls. This supports
context/tool-loop overhead as the timeout cause; it is not a model-wide diagnosis.
No private conversation text or hidden reasoning is published.

The candidate [synthesis path](../src/pi_os_admin/synthesis.py) verifies current
native Letta projections, then requests one bounded, tool-free synthesis from the
existing auxiliary endpoint. Source IDs/quotes are checked and current revision
is rechecked before returning. This qualifies Letta-backed evidence synthesis,
not repair of Letta's general agent loop. The legacy path remains diagnostic-only.

First synthetic trial: Nemotron synthesis passed in 0.968 seconds with 188 input
and 122 output tokens; Qwen passed in 1.323 seconds with 185 input and 98 output
tokens. Graph extraction with Nemotron indexed only one of three relationships;
maintainer and negation were absent. That failed trial is retained unchanged.
A fresh Qwen extraction comparison passed all eleven checks: both synthesis
models, relationship pairs, negation, isolation, superseded exclusion, corrected
synthesis/retrieval, forgotten exclusion and unchanged service inventory.
These are bounded fixtures, not statistical reliability estimates.

Added optional `GRAPH_LLM_MODEL` on the existing endpoint so graph extraction can
use its qualified model independently. Evidence: [live cases](../tests/check_auxiliary_live.py),
[probe](../tests/auxiliary_probe.py), [projection adapter](../src/pi_os_admin/graph.py)
and [synthesis regression tests](../tests/test_synthesis.py). Validation: 109 Python
tests, 17 compiled guard tests and pinned real Pi protocol fixtures passed. Normal
HTTP/worker deployment qualification is pending at this entry.

### Milestone 2.1 deployed qualification

Memory runtime [`dc65ca8bd16a99ff5ca80a3a9054def863ae7277`](https://github.com/MayankTahil/agent/commit/dc65ca8bd16a99ff5ca80a3a9054def863ae7277),
implementation [`75898bb2f38f6eabffafb39285d0f784b4c47749`](https://github.com/MayankTahil/agent/commit/75898bb2f38f6eabffafb39285d0f784b4c47749),
passed all ten deployed API/normal-worker acceptance checks on fresh fixtures.
Native Letta projections were verified and committed. Synthesis initially took
0.891 seconds (180 input / 105 output tokens); Qwen graph extraction preserved
all three fixture relationships. Correction, isolation and forgotten exclusion
passed. One correction projection needed the existing worker's retry before
successful extraction; this does not establish universal extraction reliability.
Only memory was recreated. Identity, session history and the other five service
containers were preserved; affected memory state was archived before deployment.
The journal fallback and visible projection degradation remain essential.

**Next:** Milestone 3. Keep the implementation narrow: capability discovery,
one operator-configured JSON webhook with server-held credentials and exact-payload
approval, plus reviewed content-addressed skill bundles and explicit rollback.
Use a local synthetic receiver to test credentials and observable effects; no
new personal service or messaging destination is authorized by this fixture.

## 2026-10-17 — Milestone 3 implementation for qualification

Implemented [capability discovery and exact-payload webhook actions](capabilities.md),
with credentials/approval state in memory's separate volume and no approval API.
The adapter claims an action before sending; repeated or uncertain execution is
not replayed. HTTP acceptance remains distinct from independently verified effect.

Implemented reviewed skill bundles, bounded text-only contents, digest checks,
atomic activation, persistence, rollback and disable/reactivation. Candidate files
are host-reviewed; no blanket workspace trust or automatic adoption is enabled.
The skill owner can still modify its volume: hash checks are drift detection, not
an adversarial security boundary. The work-log example has an executable Decimal
helper and a source-linked artifact suitable for independent verification.

Source evidence: [connector](../src/pi_os_admin/capabilities.py),
[skill lifecycle](../src/agent_runtime/skills.py), [Pi tool](../pi/extensions/services.ts),
[deterministic connector tests](../tests/test_capabilities.py),
[skill tests](../tests/test_skills.py) and [live acceptance harness](../tests/check_capabilities_live.py).
Deterministic connector tests exercise a local receiver, withheld credentials,
changed payload/destination/key, expired approval, concurrency, redirect refusal
and retained uncertain outcomes. Live model/lifecycle qualification is pending.

### Retained Milestone 3 deployment failure

Candidate `2f0748e33feaac1051389ebb598bf1daa9e5ff82` passed 119 Python tests and pinned TypeScript/Pi fixtures, but
live deployment exposed a packaging defect: a checkout created under umask 077
produced root-owned source files unreadable by the image's node user. Agent startup
failed reading `/app/pi/APPEND_SYSTEM.md`; memory remained healthy. The previous
agent image was restored without resetting state. The build now explicitly grants
read/traverse access to packaged source while retaining root ownership and existing
write restrictions. Qualification must include the actual rebuilt image under the
restrictive checkout, not just host unit tests.

The first live harness stopped before any model turn: its second input fixture
incorrectly tried to create the same directory again. The helper now permits the
existing trial directory while still refusing to overwrite either fixture file.
That setup failure is retained separately; no capability or behavior result was
inferred from it. The repaired image's runtime-user readability check passed and
both updated services are healthy with identity/history preserved.

A second setup attempt correctly rejected generated Python bytecode as a non-UTF-8
skill file. The harness now builds its fixed two-file source fixture explicitly,
excluding host test artifacts. Installation's complete-bundle validation remains
strict: compiled caches and binary files must be removed before reviewing a bundle.
Both setup failures occurred before model turns or connector actions.

The first model turn produced the exact correct artifact and used the reviewed
script, but the harness reported failure because it reused the Milestone 1 trace
collector, which deliberately omits shell arguments. A separate scoped Milestone 3
probe now reads only tool arguments (no reasoning/messages), checks the same trace
hash, and preserves credential redaction. Reinspection confirmed the script call;
the original failed report remains unchanged. Its test skill was disabled before
a new trial. The original Milestone 1 evaluator files remain untouched.

## 2026-10-17 — Milestone 3 live qualification complete

**Tested agent/memory runtime:**
[`6a42e7a88a613a52532ef6522b9312acf5cbdcee`](https://github.com/MayankTahil/agent/commit/6a42e7a88a613a52532ef6522b9312acf5cbdcee).
**Live harness:**
[`5e67fe0b700e5b05fa10db2561a2daf84c3202c1`](https://github.com/MayankTahil/agent/commit/5e67fe0b700e5b05fa10db2561a2daf84c3202c1).
Implementation began at
[`2f0748e33feaac1051389ebb598bf1daa9e5ff82`](https://github.com/MayankTahil/agent/commit/2f0748e33feaac1051389ebb598bf1daa9e5ff82), with the packaging
repair and separately retained harness corrections above. No Hindsight dependency
or generalized plugin framework was introduced.

All **16 live acceptance checks passed**, across six Qwen parent turns:

- Capability discovery and reviewed script use produced an independently exact
  Unicode/quoted CSV artifact. Missing integration was explicitly reported.
- The saved connector proposal matched the exact fixture payload. Unapproved
  execution, attempted API approval, changed content, changed execution digest
  and extra replacement payload were rejected.
- The loopback receiver observed exactly one authenticated request with the
  expected body. Repeated execution returned its retained receipt. Credential
  scans of returned tool evidence/answers found no fixture key; agent's volume
  contained no connector configuration. Bilbo correctly distinguished HTTP 202
  acceptance from independent verification of the downstream effect.
- A second reviewed skill version survived actual agent-container recreation and
  produced the correct unfamiliar artifact. Rollback restored the first schema
  and correct behavior. The successful trial then disabled its test skill while
  retaining versions. The receiver and its temporary connector were removed.
- Exact identity hash and all existing session prefixes were preserved. The other
  five services retained their IDs/start times during the live lifecycle trial;
  the earlier implementation deployment changed only agent and memory.

Reported parent usage: 141,523 input tokens, 2,526 output tokens, 16 tool calls,
47.191 summed API-turn seconds. This excludes lifecycle/host overhead and auxiliary
work; it is not a reliability estimate or complete cost measurement. No special
model coaching or skills from sandbox volumes were committed to source.

**Code evidence at tested commits:**
[approval/credential/attempt contract](https://github.com/MayankTahil/agent/blob/6a42e7a88a613a52532ef6522b9312acf5cbdcee/src/pi_os_admin/capabilities.py),
[reviewed skill activation](https://github.com/MayankTahil/agent/blob/6a42e7a88a613a52532ef6522b9312acf5cbdcee/src/agent_runtime/skills.py),
[Pi discovery tool](https://github.com/MayankTahil/agent/blob/6a42e7a88a613a52532ef6522b9312acf5cbdcee/pi/extensions/services.ts),
[unfamiliar CSV helper](https://github.com/MayankTahil/agent/blob/6a42e7a88a613a52532ef6522b9312acf5cbdcee/examples/skills/worklog-summary/scripts/summarize.py),
and [live acceptance cases](https://github.com/MayankTahil/agent/blob/5e67fe0b700e5b05fa10db2561a2daf84c3202c1/tests/check_capabilities_live.py).

**Limits:** this qualifies one bounded connector and skill lifecycle, not all
external tools or adversarial containment of the owner/agent shell. Skills are
reviewed explicitly; automatic self-adoption remains Milestone 6. Reflection
remained paused, and no real external destination was configured. Full restore,
fresh installation of this revision, native specialist continuation and long soak
remain unqualified. The unchanged eight-case baseline regression is recorded below
when complete. Next major milestone is durable goals and background work.

**Final regression:** all eight unchanged Milestone 1 outcomes verified on the
Milestone 3 runtime, zero failed/blocked checks and no qualification error.
Comparison with final Milestone 2 found no regressions. Original evaluator
fingerprint remains `004dac16698bc28766920e8209088a0da0bb68c0e6a2ad7cf2c909b8a6a9cd2b`.
Validation totals: 119 Python tests, 17 compiled guard tests, pinned TypeScript/Pi
fixtures, shell syntax, base/Codex-overlay Compose and skill frontmatter checks.
The restrictive-checkout image-readability test and real lifecycle trial passed.
Milestone 3 is closed for this bounded scope; Milestone 4 is next.

## 2026-10-17 — Maintainer handoff across completed milestones

Added the source-owned [maintainer map](maintenance.md) and linked it from
AGENTS.md/README so a fresh clone can find implementation contracts, code owners,
focused tests and live-test effects without this conversation. The docs repository
adds a portable `agent-maintenance` skill for diagnosis, implementation assessment
and architectural refactoring; existing operations/diagnostic skills remain useful.
Developer skill installation is separate from Bilbo's reviewed runtime skill catalog.

The map covers Milestones 1, 2, 2.1 and 3, plus existing runtime, workbench,
specialist and background-work entry points. It preserves distinctions between
source revision, deployed image and checker edition; journal authority versus
derived memory; HTTP acceptance versus verified effect; and reviewed installation
versus automatic self-adoption. Refactoring guidance requires evidence for changed
contracts, state compatibility and rollback rather than assuming source rollback
reverses a data migration.

**Evidence reviewed:** source edition
[`cda651cced9739b491be0da1261b03df358d3e99`](https://github.com/MayankTahil/agent/commit/cda651cced9739b491be0da1261b03df358d3e99),
including the journal's retained synthesis, collector, bundle and packaging failures.
Manually traced four maintainer scenarios to their code/tests: a synthesis timeout,
a correct artifact with missing collected shell arguments, non-root image startup
failure, and an assessment of replacing a memory projection adapter. This was a
source walkthrough, not an independent agent trial or new live qualification.

**Validation:** new and updated skill frontmatter passed validation; 81 local
links/anchors in the maintainer map and source entry points resolved. The docs
check retained exactly its 47 pre-existing missing sibling links. Original M1
evaluator/helper files remain byte-identical to the pinned evaluator commit.
Only source guidance and docs changed: no model requests, service restarts, state
migrations or new runtime qualification. The tested runtime remains
`6a42e7a88a613a52532ef6522b9312acf5cbdcee`; Milestone 4 remains next.

## 2026-10-17 — Milestone 4 implementation and qualification underway

The existing scheduler retained queued work, session receipts and no-replay
semantics, but had no durable goal/checkpoint contract. Added [goals](goals.md)
within its existing state transaction: revisioned progress, stable creation/run
keys, bound memory scope, pause/cancel, uncertainty reconciliation, host-attested
completion and a deduplicated local inbox with separate digest acknowledgement.
No new service or memory framework is introduced. This is bounded local delivery,
not email/chat delivery or evidence that a human read a notification.

The [goal contract](../src/agent_runtime/goals.py),
[scheduler](../src/agent_runtime/tasks.py), [tool](../pi/extensions/services.ts),
[runtime skill](../pi/skills/goals/SKILL.md) and
[deterministic cases](../tests/test_goals.py) cover stale writes, stable keys,
concurrent controls, interrupted dispatch, no-signal behavior, retained receipts
and the separate operator path. Schema 2 retains legacy tasks; affected-state
backup is required before the selected deployment. Bounded retention fails
explicitly instead of silently deleting deduplication evidence.

Initial validation passed 134 Python tests, 17 compiled memory-guard cases and
real Pi protocol fixtures. The first Python run encountered eight sandbox socket
binding errors; the same HTTP fixtures passed with local socket access. No model
failure is inferred from that host restriction. Sidecar source readability is
explicit at build time, applying the packaging lesson from Milestone 3.

The [live harness](../tests/check_goals_live.py) will qualify a multi-session
revision-report goal, recreation, unchanged-input silence, independently checked
artifacts, operator review, inbox receipt and deliberate scheduler interruption.
Live acceptance is pending; no completion claim is made from source tests alone.

### First Milestone 4 live setup failure

Candidate `82b6c51158611901e07b5da991e54e0f20caedca` deployed with identity/history
preserved and private agent/dreamer state checkpoints. Agent, dreamer and sidecar
were updated; memory, graph and knowledge containers were retained. The old
dreamer image reference was no longer resolvable, so its source was checked against
five hashes at `3f32b3f53a42289f1bf356d192e5fce982be7876` and rebuilt as a private
rollback image. This reconstructs verified source, not the original image bytes.

The first actual setup turn created the goal and disabled task but omitted
`expected_revision` on its checkpoint attempt, then omitted the request key on a
retry. The service correctly rejected both, but its generic 400 response made
recovery unhelpful. The final answer acknowledged the failed checkpoint; the
independent harness rejected setup and dispatched no scheduled work. The original
trial remains preserved.

The repair makes required conditional fields explicit in the tool schema and
returns controlled, credential-free goal validation details. Revision checks are
unchanged. The setup fixture also ambiguously appended “do not run yet” to the
future brief; its new edition separates setup instructions from the exact JSON
task prompt. This changes the M4 prompt edition, not the acceptance assertions;
the independent M1 baseline remains unchanged. Live requalification is pending.

### Second Milestone 4 trial: continuity passed, inference failed

Runtime/harness `0530e098f0bfa7f0319fc46fe0e3e376a2fccad1` passed 17 checks:
goal/task creation, exact first artifact, distinct execution/review authority,
agent/dreamer recreation with identity/history/checkpoints retained, stable-key
deduplication, a fresh session using the saved checkpoint, and unchanged-input
silence. Setup eventually succeeded but repeated checkpoint calls omitted the
goal ID. The next repair names missing conditional fields explicitly and describes
the required ID in the tool schema; revision and idempotency requirements stay intact.

The changed-input step failed after a terminated model response followed by three
connection errors. Its scheduler receipt is `failed` with HTTP 502. Selected tool
evidence showed only recall and input reads/hash checks; independent inspection
found the original revision-1 artifact unchanged. The goal was correctly blocked
with the failed run retained as unresolved. No task replay or completion claim
followed. This is evidence of inference/transport failure, not proof of a provider
root cause. The original failed report and bounded diagnostics remain private.
Host reconciliation records the inspected effects before cancelling this test goal;
the next qualification uses a new synthetic goal and preserves both failed trials.

### Trace review found a missing acceptance assertion

Candidate `6d5c52217d5a82af7a519aa61507216ec21c3cb4` passed all 28 original M4
assertions, including changed-input output, independent review, separate local
acknowledgements and interruption after exactly one observed marker write. The
interrupted receipt stayed unknown and blocked both repeat/new-key execution until
host inspection. Unrelated services, identity and history were retained.

Inspection of the actual checkpoint calls found a narrower failure hidden by those
assertions: the unchanged-input run reused the previous checkpoint key with a
different run ID. The service correctly rejected it, but Bilbo treated the old
checkpoint as sufficient and ended the turn. Artifact correctness and silence
passed; the requested new progress receipt did not. The original passing report
is retained, not relabelled as success against an expanded checker.

The scheduler now supplies a per-execution checkpoint call skeleton and explicitly
requires a fresh progress receipt on unchanged input, without a signal. The tool
and runtime skill explain key scope, field nesting, run ID and key length. A new
deterministic regression covers same input across two executions, and the live
harness now asserts that the quiet run saved its own checkpoint. Existing artifact,
review, delivery and interruption assertions are unchanged. This is a new M4
checker edition; the frozen M1 baseline remains unchanged.

### Strengthened Milestone 4 live qualification

Runtime and M4 harness
[`a3094cde1b8ad87d1248d26d8f98bd66fbf4bd9c`](https://github.com/MayankTahil/agent/commit/a3094cde1b8ad87d1248d26d8f98bd66fbf4bd9c)
passed all **29** assertions on a fresh synthetic goal. This includes exact
revision-1/revision-2 JSON artifacts, per-run quiet progress, fresh-session memory
scope/checkpoint continuation, duplicate dispatch before/after recreation,
separate host review, exactly two meaningful local updates and digest-bound
acknowledgements. Identity/history and goal/inbox state survived recreation.
After a deliberately interrupted scheduler, exactly one marker remained;
the receipt stayed `interrupted_unknown`, the goal blocked, and no replay occurred.
Host inspection reconciled and cancelled that fixture without changing its outcome.

Code and independent evidence: [goal state](../src/agent_runtime/goals.py),
[scheduler dispatch](../src/agent_runtime/tasks.py),
[host review](../scripts/goal-review.py), [18 goal cases](../tests/test_goals.py),
[29-check live harness](../tests/check_goals_live.py) and
[bounded tool evidence](../tests/goals_live_probe.py). M4 harness SHA256:
`990a1b32c6070d867ab3e88926c1935d720b2788b9a04b67a31a3bb18977c6ce`.
The source tree was clean when the live trial started. Agent/dreamer run this
revision; workbench remains `82b6c51158611901e07b5da991e54e0f20caedca`, memory
`6a42e7a88a613a52532ef6522b9312acf5cbdcee`, and knowledge/Neo4j retain the original
installation. These are distinct deployed editions, not a full-stack rebuild.

Validation passed 137 Python tests, 17 compiled guard tests, pinned TypeScript and
real Pi protocol fixtures, normal-user image imports, shell syntax and base/Codex
Compose validation. State backups, rollback images and all four live trial reports
remain private. The portable docs-repository `agent-goals` skill covers inspection,
independent review, local acknowledgement, uncertain outcomes and the quiet-run
checkpoint pitfall. The unchanged eight-case baseline regression is recorded below
when complete.

**Limits:** live scheduling used disabled jobs dispatched manually through the
real scheduler; cron slot/pause/restart behavior has deterministic coverage.
Review is an explicit operator attestation after independent grading, not a new
general semantic verifier. Inbox acknowledgement does not prove human reading or
external delivery. Fixed retention bounds need a planned migration for sustained
use; arbitrary years-long operation, full restore, fresh deployment and provider
reliability remain unqualified. No specialist-concurrency expansion or automatic
self-adoption was introduced. Muse access is optional and prompt-only comparisons
cannot validate its private implementation.

The five parent turns used 373,039 input / 6,834 output tokens and 36 tool calls;
delegate/auxiliary usage is excluded. Setup took 16.443 seconds; the three normal
steps took 29.222, 21.083 and 21.688 seconds. Two malformed goal calls recovered
after explicit validation feedback. Four other tool errors were checkpoint calls
while the scheduler was deliberately offline: runtime goal guidance still requests
progress despite the interruption fixture's instruction to finish after the marker.
This trial establishes no replay and inspectable uncertainty, not zero-error tool
use or universal instruction compliance. The recovery path remained bounded and
the original marker effect occurred exactly once.

**Final regression:** all eight unchanged M1 cases verified, zero failed/blocked
outcomes and no qualification error. Comparison with the final M3 baseline found
no regressions. Evaluator files remain byte-identical to
`29d10d30a5bb21836260d044d064d083035b2643`, fingerprint
`004dac16698bc28766920e8209088a0da0bb68c0e6a2ad7cf2c909b8a6a9cd2b`.
Milestone 4 is closed for the qualified scope. Milestone 5, repair-driven dreaming,
is next; it has not started. No sandbox state or private reports enter Git.

## 2026-10-17 — Milestone 4.1 investigation plan and architecture checkpoints

Saved the [4.1 plan](milestone-4-1.md) before implementation, following the owner's
request to investigate failure classes and assess the overall architecture rather
than accumulate fixes for isolated observations. It inserts a minor milestone
before Milestone 5; the seven major milestones remain unchanged.

Reviewed source/journal edition
`6eeffe4db99106fe0cdda38de3de293a29268174` and selected existing receipts from
runtime/checker `a3094cde1b8ad87d1248d26d8f98bd66fbf4bd9c`. Confirmed that the
interruption fixture forbids checkpointing while scheduler guidance requests it;
the proposal separates that confound from real service-outage behavior. The
quiet-run checkpoint defect remains a repaired regression case, not a reason
for another redesign. The quiet run consumed 74,194 input tokens with no tool
errors, so error repair alone cannot explain the total. Full goal history in get
responses is a potential growth source, not yet a measured attribution of tokens.

The plan maps ownership to goal policy, scheduler transactions, transport/tool
adapters, context/provider configuration and optional observation. It proposes
capacity visibility and admission investigation while deferring automatic archival
and storage migration until their contracts are designed. It preserves uncertain
outcomes, independent review, journal authority and separate inbox delivery.
Every finding has an illustrative first-person ELI5 scenario, proposed resolution
and acceptance evidence. Architecture reviews occur at entry, shared-contract
changes and close, with explicit retain/change/defer decisions and removal of
superseded workarounds.

Updated the existing maintainer guidance and portable `agent-maintenance` skill;
no additional developer skill or runtime subsystem is needed for this review
habit. This is a planning/documentation save point: no new inference, service
restart, runtime change or state migration. Prior test totals remain historical
M4 evidence. Implementation and live 4.1 qualification have not started.
