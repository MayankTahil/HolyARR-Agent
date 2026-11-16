# Bilbo development roadmap

Planning edition: 2026-10-17. Seven acceptance-gated sprints, building on the
existing single-owner runtime. Milestones 1–4 are complete for their bounded
acceptance cases: independent outcome evaluation, the [memory reliability contract](memory-reliability.md),
[reviewed capabilities](capabilities.md), and [durable goals](goals.md).
The intervening Milestone 2.1 qualified bounded Letta-backed synthesis and graph fixtures. The
[development journal](development-journal.md) records the original failures,
repairs, unfamiliar cases and remaining limits. Minor [Milestone 4.1](milestone-4-1.md)
is the next planned work: investigate recovery, capacity and context costs with
architecture reviews. Sprints 5–7 remain planned.
The original planning save point is preserved in Git history.

## Intended outcome

A reproducible, self-managed general-purpose personal agent that retains useful
context, completes checkable tasks, reports uncertainty honestly, and improves
its skills and tools through a tested, reversible process. Domain-specific
derivatives should start from maintained source and clean state.

The generalized Muse architecture brief informed the plan. It is a reconstruction
and design proposal, not verified documentation of proprietary internals. Its
logical memory tiers, repair tracking and acceptance tests are useful patterns;
its product-specific UI, cloud and credential restrictions are not requirements.
The source attachment and private analysis remain outside this repository.

Muse access is optional and is not an acceptance dependency. If prompting access
becomes available, use the same synthetic briefs and unfamiliar variants to compare
observable outputs, correction handling, continuity and uncertainty reporting.
Record prompts, visible responses, elapsed time and independently checkable
artifacts where available. A prompt-only comparison cannot establish its internal
architecture, tool execution or genuine background persistence; self-descriptions
are claims, not implementation evidence. Bilbo's checks must remain useful without
Muse and measure the owner's needs rather than promise product equivalence.

## Current baseline

- Current tested agent/dreamer runtime: `a3094cde1b8ad87d1248d26d8f98bd66fbf4bd9c`.
  Memory retains `6a42e7a88a613a52532ef6522b9312acf5cbdcee`; workbench retains
  `82b6c51158611901e07b5da991e54e0f20caedca`. Knowledge/Neo4j retain the original installation.
- Original fresh-deployment runtime: `3f32b3f53a42289f1bf356d192e5fce982be7876`.
- Published capability report: documentation edition
  `90a1e400bb80f545cc723827d58202cf9d9e0681`.
- [24 live diagnostic turns](capability-baseline.md) established useful supervised
  behavior and material failures. The report distinguishes actual passes from
  coached recovery, partial results and unqualified behavior.
- Source validation at that runtime: 79 Python tests, pinned TypeScript compiler,
  shell and Compose checks. These are historical results, not a new test run.
- Working pieces include persistent identity/history, journal storage, knowledge,
  real coding/research specialists, scheduling, optional diagnostic sidecar,
  reviewed skill persistence and bounded reflection proposals.
- Milestone 2 adds 102 passing Python tests in total, 17 compiled guard tests and
  real Pi protocol fixtures. Live qualification covers current recall, project
  rejection, restart, actual compaction, journal outage and recovery.
- Milestone 2.1 qualified one bounded synthesis call over verified Letta projections
  and Qwen graph extraction for relationship/negation/correction fixtures. Nemotron
  extraction missed two relationships; one Qwen worker projection needed a retry.
  Keep journal fallback and explicit degradation; semantic completeness is unproven.
- Milestone 3 adds 119 passing Python tests in total and 16 live acceptance checks
  covering discovery, exact action approval, isolated connector credentials,
  independently graded artifacts, skill recreation and rollback.
- Milestone 4 adds 137 passing Python tests in total and 29 live goal checks:
  checkpoints across fresh sessions/recreation, quiet-run progress, exact artifacts,
  separate review/local delivery, deduplication and interruption without replay.
  All eight unchanged baseline cases verify with no regressions. Fixed retention
  bounds and operator attestation are explicit; years-long operation is unqualified.
- Open limitations include arbitrary artifacts claimed as verified, unsupported
  research dates, broader graph quality and sustained autonomous operation.
  Memory freshness receipts do not verify arbitrary prose.

Milestone 1 preserved the original runtime while measuring failures. Milestone 2
updated only the chosen sandbox's agent and memory services, preserving identity,
history and volumes. Its other four services retained their existing containers.

## Design decisions to carry forward

1. Keep the existing architecture. Logical memory responsibilities do not require
   separate databases. The journal stays authoritative; derived indexes must
   demonstrate value and expose degraded state.
2. Evaluate model, instructions, tools and runtime together. More instructions do
   not guarantee compliance, and a skill file does not establish competence.
3. Distinguish human instructions, operator diagnostics, automated work, external
   material and assistant claims. A source quotation proves provenance, not truth.
4. Feed independently verified outcomes into improvement work. Preserve failed
   attempts and track repairs until an original case and unfamiliar variants pass.
5. Separate observation from proposed behavioral change. Explicit preferences
   outrank inferred patterns; one unusual interaction must not become global policy.
6. Keep evaluation and deployment controls outside the candidate change's
   authority. Version adopted changes and retain rollback paths. Saved permissions
   remain scoped; a generated skill cannot expand them.
7. Keep general source and synthetic reusable fixtures in Git. Never commit
   sandbox volumes, private configurations, transcripts, run exports, workspace
   contents or recovery checkpoints. A source save point is not a full state backup.

## Seven sprints

| Sprint | Scope | Exit condition |
| --- | --- | --- |
| 1. Trustworthy outcomes and evaluation | Reproducible synthetic cases, independent graders, actor/evidence attribution, explicit attempted/completed/verified outcomes | Known failures are observable without trusting the final answer. Incorrect or missing artifacts cannot receive verified status. Repeat trials retain failures and expose regressions. |
| 2. Memory and context reliability | Bind memory scope, validate correction targets, retrieve current evidence, preserve source/revision references, qualify compaction and auxiliary memory paths | A correction from another session wins in both fresh and resumed sessions after restart and compaction. Wrong-project correction fails without writing. Derived-service failures remain visible with usable journal fallback. |
| 3. Safe tools and extensibility | Capability/connector contracts, credential and action boundaries, versioned skill/tool installation, discovery and rollback | An unfamiliar workflow uses an available, authorized capability; missing integrations fail clearly. Credential-use and changed-payload approval tests pass for the bounded adapter. Reviewed skills survive recreation and can be rolled back. |
| 4. Durable goals and background work | Inspectable commitments, task state/checkpoints, goal-linked schedules, execution and delivery receipts, deduplication and quiet no-signal behavior | One representative goal progresses across sessions. Interrupted or uncertain work remains inspectable without phantom completion or duplicate action. Verified delivery is distinct from execution. |
| 4.1. Investigate and harden (minor) | Failure classification and checkpoint ergonomics, capacity/admission, measured context costs; review module boundaries before changes | Versioned failure/quiet-progress/capacity cases pass; measured optimization or justified retention of baseline; no baseline regression; compatibility and deferred retention work explicit. See the [plan](milestone-4-1.md). |
| 5. Dreaming that tracks repairs | Verified outcomes as inputs, separate observations and synthesis, scoped calibration, repair records and progression metrics | A simulated week detects a recurring mistake, maintains an evidence-linked repair and improves fresh-session behavior. Noise does not cause policy drift or convert operator tests into human preferences. |
| 6. Controlled self-improvement | Isolated candidate changes, independent tests and held-out cases, bounded adoption policy, versioning, rollback | Bilbo builds a useful skill/tool improvement, passes checks it cannot weaken, adopts it within the authorized scope, survives restart and improves an unfamiliar case without regressing the baseline. |
| 7. Fresh deployment and sustained qualification | Clean installation, documentation, consistent backup/restore, recovery and multi-day use | Another developer can deploy from source and pass the suite without inherited coaching or sandbox data. Restore and recovery are demonstrated; remaining model/host limits are reported. |

Sprint 2 is the dependable-baseline checkpoint. Sprint 6 demonstrates the complete
improvement mechanism. Sprint 7 qualifies reproducibility and sustained operation.
These are scope estimates, not calendar promises; each closes on its acceptance
criteria, and significant newly discovered limitations may require re-scoping.

## Completed measurement work and next entry

Read [the baseline findings](capability-baseline.md), [architecture](architecture.md),
[field testing](field-testing.md) and [dreaming](dreaming.md). Confirm the actual
checkout, deployed source and active work before interacting with an installation;
the saved runtime status is historical evidence, not a live health check.

The first implementation unit made failures measurable before repairing them.
Its [evaluation guide](evaluation.md) and [journal](development-journal.md) preserve
the acceptance evidence. Milestones 2 and 2.1 retained those checks unchanged and qualified scope/freshness,
restart, compaction, bounded auxiliary fixtures and explicit degraded fallback.
Milestone 3 qualified a concrete capability workflow, exact-payload approval,
reviewed installation and rollback. Milestone 4 qualified one representative goal
across fresh sessions and interruptions, with distinct execution/review/local
delivery receipts and no duplicate action. Next is minor [Milestone 4.1](milestone-4-1.md):
investigate retained failures, expose capacity, measure context costs, and improve
the existing modules where evidence supports it. Architecture checkpoints guard
against turning isolated model or fixture problems into permanent machinery.
Then Sprint 5 will feed independently
verified outcomes into evidence-linked repair records, then test a simulated week
and unfamiliar cases without turning operator fixtures into human preferences.
Keep these goal/capability contracts and the original memory cases as regressions.
The original Milestone 1 scope below remains the reference:

1. Define a minimal outcome/evidence contract: originating actor, task/run, claimed
   action, target, execution status, validation status, checker identity/version
   and evidence reference. Decide which facts the runtime can establish and which
   require an independent grader; do not label model assertions as validation.
2. Implement portable synthetic cases for wrong-project correction, stale recall
   after another session's correction, and incorrect checklist output claimed as
   verified. Add a silent-write failure case and unfamiliar input variants.
3. Compare actual artifacts and current journal records with expected outcomes.
   A baseline model failure should be reported as a failure even when transport,
   tool invocation and final response all completed successfully.
4. Preserve separate baseline and repaired results. Keep runtime trials and
   provider responses private; commit only reusable code, synthetic fixtures and
   sanitized measurements. Avoid automatic replay of uncertain operations.
5. Run relevant deterministic tests and a bounded live evaluation on the chosen
   test installation. A synthetic protocol fixture does not establish model quality.
   Record model settings and separate parent/delegate/auxiliary usage where known.

Initial inspection points: `scripts/interact.py`, `src/agent_runtime/turns.py`,
`src/agent_runtime/tasks.py`, `src/agent_runtime/dreaming.py`,
`src/pi_os_admin/store.py`, `pi/extensions/memory.ts`, and the existing runtime,
interaction, memory and task tests. These are starting points, not a prescribed
implementation or authorization to alter every component.

For operator access, discover the chosen running project with
`./agent interrogation --json`; attach using `interrogation NAME` or the target
checkout's `./agent desk --attach-only`. The docs repository maintains the
`agent-diagnostics` and `interrogation` skills. Local installation names, paths,
evidence locations and prior deployment approvals belong in the private handoff.

## Scope boundaries

The plan qualifies representative workflows and a mechanism for acquiring more.
It does not promise universal skill mastery or unrestricted self-modification.
Native specialist conversation continuation should be evaluated when a workflow
needs it; current adapters use independent calls.

Additional personal-service connectors, broad browser coverage, voice/mobile
interfaces, fully local model deployment and model fine-tuning are later tracks.
The initial improvement loop changes stored context, procedures and maintained
software, not model weights. Hosted inference and proprietary specialist CLIs
remain replaceable dependencies; self-managed storage does not imply that all
processing is local or that the current project has completed an open-source release.

At resumption, agree a bounded workflow for any new external integration and apply
the owner's existing authorization without inventing blanket approval. Preserve
unrelated installations and owner data. Review a concrete proposed change before
any new consequential action outside the authorized scope.
