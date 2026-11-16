# Maintainer map: diagnosis and architectural changes

Use this map to find the contract, implementation and smallest useful check for a
standalone agent. Read the checkout's [working agreement](../AGENTS.md) first.
The [architecture](architecture.md) describes ownership; the
[journal](development-journal.md) records dated failures and commit-pinned evidence;
the [roadmap](development-roadmap.md) distinguishes completed and planned work.
Those historical results do not establish the health of another installation.

The portable developer skill is maintained in
[pi-os-docs/skills/agent-maintenance](https://github.com/MayankTahil/pi-os-docs/tree/main/skills/agent-maintenance).
This guide also works from an agent-only clone. Developer skills belong in the
host coding agent's skill directory; Bilbo's runtime skills are a separate catalog.

## Establish what is actually running

Run source inspection from the maintained Git checkout. If diagnosing a live
installation, use `./agent interrogation --json` to find its original Compose
project/root/files. Record these separately from the source checkout. Inspect only
the selected stack. The Develop pane is a container shell in `/workspace`;
`/app` is image-baked source, and host lifecycle operations require the Docker host.

Keep three independent identities in a finding:

- **Source:** full Git commit and relevant local diff.
- **Runtime:** affected container/image IDs, build revision when evidenced, sampled
  source hashes and nonsecret model/prompt settings. A checkout HEAD or mutable
  image tag does not prove which code the running container contains.
- **Checker:** harness commit, checker fingerprint, case set and private report
  reference. A new collector's verdict may differ from the original collector's.

`./agent observe --run-id ID` reads bounded observable evidence without another
model turn. It omits tool bodies and hidden reasoning; inspect only the relevant
private trace when arguments/results are needed. Avoid whole environment/config
dumps. A healthy process, installed CLI, successful tool response and verified
task outcome are distinct observations.

## Contract to code and test map

Paths below are relative to this repository. Read the linked contract and the
relevant implementation/tests, rather than loading every guide.

| Area / symptom | Contract and first code to inspect | Focused checks |
| --- | --- | --- |
| M1: confident completion, missing artifact, disputed grade | [Evaluation](evaluation.md); [graders](../src/agent_eval/outcomes.py), [collector](../src/agent_eval/probe.py), [runner](../src/agent_eval/runner.py), [target ownership](../src/agent_eval/target.py) | [test_evaluation.py](../tests/test_evaluation.py); `./agent evaluate run` |
| M2: stale resumed recall, wrong project, correction rejected | [Memory contract](memory-reliability.md); [journal/revisions](../src/pi_os_admin/store.py), [dispatch](../src/pi_os_admin/memory.py), [Pi guard](../pi/lib/memory-guard.ts), [extension](../pi/extensions/memory.ts), [scope propagation](../src/agent_runtime/services.py) | [test_memory_freshness.py](../tests/test_memory_freshness.py), [test_memory.py](../tests/test_memory.py), [guard fixtures](../tests/memory-guard.test.mjs); `check_memory_docker.py`, `check_memory_live.py` |
| M2.1: synthesis timeout, missing graph fact, projection degraded | [Derived services](memory-reliability.md#derived-services-and-bounded-context); [bounded synthesis](../src/pi_os_admin/synthesis.py), [graph extraction/filtering](../src/pi_os_admin/graph.py), [native projection](../src/pi_os_admin/adapters.py), [worker](../src/pi_os_admin/memory.py) | [test_synthesis.py](../tests/test_synthesis.py); `check_auxiliary_live.py --deployed` |
| M3: action refused, uncertain receipt, duplicate-send concern | [Capabilities](capabilities.md); [approval/attempt state](../src/pi_os_admin/capabilities.py), [HTTP dispatch](../src/pi_os_admin/memory.py), [tool discovery](../pi/extensions/services.ts), [host control](../scripts/control.py) | [test_capabilities.py](../tests/test_capabilities.py); `check_capabilities_live.py` |
| M3: skill absent, rejected bundle, drift or rollback | [Reviewed skills](capabilities.md#review-activate-and-roll-back-skills); [bundle/activation](../src/agent_runtime/skills.py), [host CLI](../scripts/skills.py), [Pi configuration](../src/agent_runtime/configure.py) | [test_skills.py](../tests/test_skills.py); `check_capabilities_live.py` |
| M4: goal lost, stale checkpoint, duplicate step, uncertain run or disputed delivery | [Goals](goals.md); [goal contract](../src/agent_runtime/goals.py), [scheduler transaction](../src/agent_runtime/tasks.py), [operator dispatch](../src/agent_runtime/main.py), [host review](../scripts/goal-review.py) | [test_goals.py](../tests/test_goals.py); `check_goals_live.py` |
| Runtime/identity/lock/model or image startup failure | [Identity](identity.md), [model backends](model-backends.md); [turns](../src/agent_runtime/turns.py), [configuration](../src/agent_runtime/configure.py), [backend guard](../scripts/backend.py), [Dockerfile](../Dockerfile) | [test_runtime.py](../tests/test_runtime.py), [test_backend.py](../tests/test_backend.py); image startup/readability as its normal user |
| Sidecar/panes/attach failure | [Workbench](workbench.md); [host launcher](../scripts/workbench.py), [discovery](../scripts/interrogation.py), [snapshot](../src/agent_workbench/snapshot.py) | [test_workbench.py](../tests/test_workbench.py), [test_interrogation.py](../tests/test_interrogation.py); strict attach and core-ID comparison |
| Provider login/manual onboarding | [Connection contract](provider-connections.md); [supervisor](../src/agent_runtime/provider_auth.py), [credential routing](../src/agent_runtime/provider_settings.py), [tools](../pi/extensions/provider-connections.ts) | test_provider_connections.py, test_codex_auth.py, test_codex_delegate.py; check_providers_runtime.py (offline); check_providers_live.py (paid, isolated); owner-completed provider login |
| Specialist installed but unusable | [Specialists](specialists.md); [delegates](../src/pi_os_admin/delegates.py), [service bridge](../src/agent_runtime/services.py) | [test_runtime.py](../tests/test_runtime.py); selected provider preflight plus a bounded real task |
| Background duplicate/uncertain work or reflection drift | [Scheduling](scheduling.md), [dreaming](dreaming.md); [tasks](../src/agent_runtime/tasks.py), [dreaming](../src/agent_runtime/dreaming.py) | [test_tasks.py](../tests/test_tasks.py), [test_runtime.py](../tests/test_runtime.py); inspect existing receipts before any dispatch |

Durable goal coordination passed 29 bounded Milestone 4 live checks; consult the
journal for checker editions, retained failures and limits. Repair-driven dreaming
and automatic self-adoption remain later gates. Scheduler/reflection availability
does not establish those outcomes.

## Choose checks by their effects

Run commands from this checkout. Replace target placeholders explicitly. Read a
live harness before running it on a different source edition.

For a source-only diagnosis, start with the affected Python test module:

```sh
PYTHONPATH=src python3 -m unittest discover -s tests -p 'test_synthesis.py' -v
```

Use the broader Python suite when the change crosses modules. For Pi guard/API
changes, `python3 tests/check_memory_docker.py --image INSTALLED_IMAGE` uses the
image's pinned compiler/Pi with isolated protocol fixtures. It creates a temporary
container with ephemeral test output; it does not qualify a live model or deployed stack.
Packaging changes also need an actual built-image startup/readability check under
the configured non-root user. Unit tests cannot catch every image permission error.

| Live command (add `--root /absolute/sandbox --project COMPOSE_NAME`) | Effects / qualification boundary |
| --- | --- |
| `./agent evaluate run` | Calls the configured model; writes synthetic workspace and journal fixtures, sessions and private reports. No lifecycle exercise. Preserves failures. |
| `python3 tests/check_memory_live.py` | Sends model requests and writes memory/session fixtures. `--lifecycle` also restarts agent, compacts a real Pi session, and stops/restores memory to test outage behavior. |
| `python3 tests/check_auxiliary_live.py --deployed` | Writes synthetic journal/projection fixtures and uses auxiliary inference through the installed API/worker. Omitting `--deployed` tests candidate synthesis/direct graph adapters, not worker integration. |
| `python3 tests/check_capabilities_live.py` | Configures a temporary local receiver, approves its fixture action, installs/changes test skills and writes artifacts/receipts. `--lifecycle` also recreates agent while retaining volumes. |
| `python3 tests/check_goals_live.py` | Writes synthetic goals/tasks/files and uses inference. Checks independent artifacts and local inbox receipts. `--lifecycle` recreates agent/dreamer, then interrupts dreamer during a harmless marker task to qualify unknown outcomes without replay. |

These are active qualification runs, not health reads. Use an owner-selected test
installation, idle ordinary turns, paused reflection and disabled scheduled work
as required by the harness. A new session does not isolate shared volumes or
memory. An evaluator lock excludes other evaluators, not human API clients.
Apply existing authorization; obtain missing authorization only for an actual
out-of-scope action. Preserve/restore prior background policy and inspect retained
fixture state after failures before cleaning only that run's resources.

## Findings that change diagnosis

- **Freshness is narrower than truth.** Journal revision/generation and exact
  scope govern current recall. The final guard checks structured records and known
  citations, not arbitrary prose entailment. Inspect finalized output separately
  from streamed drafts. An empty bounded search is not proof of absence.
- **Auxiliary health is layered.** Native Letta MemFS projection, bounded synthesis,
  graph extraction and worker indexing have separate evidence. M2.1 bypassed the
  looping Letta synthesis conversation with one bounded tool-free call; it did not
  repair the general Letta conversation loop. Inspect the selected route and its
  evidence budget before raising timeouts. Keep journal fallback and warnings.
  Graph fixtures qualified particular relationships; they did not prove completeness.
- **Missing collected arguments do not prove a missing call.** M1 deliberately
  omits arbitrary shell/capability bodies. M3's
  [scoped probe](../tests/capabilities_live_probe.py) collects those specific fields
  and checks the same trace hash. Preserve bounded redaction and checker provenance
  when diagnosing a collector failure; do not weaken the artifact requirement.
- **Uncertain actions cannot be blindly retried.** The adapter commits `sending`
  before HTTP. A timeout/crash may follow a delivered action; inspect receipts and
  independent destination evidence. A 2xx receipt establishes acceptance, not
  downstream effect. This boundary does not replace shell/specialist authority.
- **A failed goal step may have performed work.** Scheduler HTTP 502 or a model
  connection error does not prove absence of effects. Inspect the persisted
  `session_id` even if the failed receipt lacks `agent_run_id`, then check the
  artifact/destination independently. Record host reconciliation before choosing
  a follow-up; retain the original failed status and dispatch key. M4's journal
  records a real inference failure with an unchanged artifact and blocked goal.
- **A content hash proves bytes, not approval or safety.** Review all skill files;
  generated `__pycache__` is a rejected binary input, not a reason to loosen bundle
  validation. Current-byte checks detect drift in agent-owned volumes; they do not
  make those files tamper-proof. Test actual loading in a fresh turn.
- **Host and container permissions differ.** M3's retained startup failure arose
  from restrictive host file modes copied into a non-root image. Preserve public
  source readability without making credentials readable or source world-writable.
  See the journal's deployment failure and repair evidence.

## Assess a refactor before expanding it

Describe the observed problem, affected contract and measured benefit. Identify
which component owns authority and which data is derived; an extra service or
memory framework needs demonstrated benefit, not just a different API shape.
For example, replacing a projection adapter can retain the journal contract, but
replacing the journal requires migration and requalification of lineage, scope,
revision checks, idempotency and outage recovery.

For a meaningful architectural change, record a short proposal covering:

1. Current behavior and code evidence; proposed behavior and callers/data touched.
2. Contracts retained or deliberately changed, including concurrency, timeouts,
   uncertain outcomes, credentials, message attribution and resource bounds.
3. State compatibility, migration/rollback, and which service images must change.
   Agent `/data` and memory `/data` are different volumes. Source rollback alone
   cannot reverse a data migration. Use [redeployment](redeployment.md) for lifecycle.
4. The failing reproducer, unfamiliar variant and affected regression checks, with
   acceptance criteria decided before candidate implementation.

Keep the existing M1 checker and cases for historical comparisons; the evaluator
guide requires identical fingerprints/task sets. If the checker needs a legitimate
change, version it and run both candidates against the new edition. Keep old
receipts; do not compare incompatible scores or let a candidate redefine success.
Distinguish model, prompt, adapter, runtime, deployment and instrumentation faults
before choosing where to repair them.

## Architecture checkpoints

At milestone entry, before a shared contract/state change, and at milestone close,
step back from the latest failure and check the [architecture](architecture.md).
The [4.1 plan](milestone-4-1.md) applies this to progress, capacity and context cost.

- Identify the owner of each state transition, retry decision and source of truth.
  Keep adapters thin and diagnostics optional. A module boundary does not require
  a new service; a second queue/writer needs demonstrated transactional value.
- Separate isolated model behavior, contradictory fixtures and missing assertions
  from reproducible implementation defects. Exercise an unfamiliar case before
  generalizing a repair; adding prompt rules is not the default response.
- Compare the smallest local change with retaining the current design. Introduce
  an abstraction when a real caller or test needs the boundary, not for hypothetical
  future backends. Measure costs before optimizing them.
- Check compatibility, source/prompt growth, stale workarounds and dependencies.
  Remove superseded instructions, duplicate policy and unnecessary branches.
  Preserve receipt semantics and independent graders during refactoring.
- Record a short retain/change/defer decision with evidence, owner, tradeoff,
  rollback and a concrete trigger to revisit deferred work. For user-facing
  findings include an ELI5 first-person example of observed and proposed behavior;
  keep the illustration distinct from actual model output and implementation facts.

Update this map when ownership or test commands change. Update architecture/ADRs
when contracts change and the journal when new evidence changes a conclusion.
Record full source/runtime/checker commits, actual checks, retained failures,
private evidence references and remaining limits. Commit sanitized findings and
reusable fixtures only. Fresh clones need reproducible procedures; they must not
depend on another owner's private reports or inherited sandbox state.


For adding another specialist, use the host developer skill at
[skills/bilbo-specialist-onboarding/SKILL.md](../skills/bilbo-specialist-onboarding/SKILL.md).
It creates a reviewable provider blueprint and runtime skill, maps the backend and
client contracts, and separates source coverage from owner login and verified
execution. Existing providers use provider_login and provider_configure directly.

The local Mac app is maintained in separate private MayankTahil/agent-voice.
Its standalone client tests and optional AGENT_BACKEND_SOURCE cross-check live
there; backend API, privacy and packaged Pi checks remain here. See install.md.
