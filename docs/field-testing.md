# Field testing a persistent personal agent

The objective is a repeatable fresh installation that learns useful context,
finishes delegated work, and accurately reports its limits. A convincing answer
is not sufficient: inspect tool receipts, artifacts and retained state.

The [fresh deployment baseline](capability-baseline.md) applies this procedure to
24 live turns. The [memory reliability contract](memory-reliability.md) addresses
its scope and freshness defects. Keep testing the original scenarios and unfamiliar
variants; successful guided recovery alone does not qualify a repair.

The [independent evaluator](evaluation.md) now automates the initial artifact,
correction and resumed-recall cases against an explicitly selected sandbox. See
the [development journal](development-journal.md) for commit-pinned results.

## Working together

Start an owner session with `./agent chat --session-id sandbox`. For individual
turns use `./agent ask --session-id sandbox "your request"`. The latter releases
the turn lock after each answer; an open interactive terminal holds it for the
whole chat and can delay scheduled tasks.

The operator can review the same saved conversation without inserting messages:

```sh
./agent observe --session-id sandbox --limit 20
./agent observe --run-id latest
./agent dream '{"action":"status"}'
./agent schedule '{"action":"history"}'
```

The observer reads existing data on demand. It does not automatically send it to
another assistant or wake a consultant in the background. Ask the consultant to
review the latest exchange, or relay prompts through the consultant while keeping
the agent's answers clearly attributed. Never copy provider credentials into a
conversation. Observation omits thinking/tool bodies and masks known active keys;
it is not a complete scanner for arbitrary secrets in free text.

Keep test fixtures and private evaluation receipts under `work/lab` or `private`,
which are ignored by Git. Use a separate `lab-baseline` memory project. Label
operator-generated prompts as automated checks, and keep scheduled reflection
paused during synthetic checks. The current reflection reader excludes scheduled
briefs from human evidence, but does not yet have explicit human/operator origins
for all other sessions. Do not inject invented personal preferences for testing.

## Direct developer interaction

The portable `agent-diagnostics` skill in the docs repository describes this workflow.
Save a synthetic prompt privately and send it once through the local agent API:

```sh
./agent interact --session qualification-example --prompt-file private/probe.txt \
  --follow --project qualification-example
```

The helper labels the prompt as an operator test, records a private receipt, and
selects the diagnostic session in the sidecar. The human can run
`interrogation agent-lab` (substitute the target project) and watch Conversation
and Evidence. The same session ID continues the conversation. The project option
selects only the memory view: use `memory project NAME` in the prompt to bind scope.
Direct API callers can instead set `memory_project`; native ask/chat accepts
`--memory-project NAME`. The selected scope persists in session metadata across
later turns and compaction. Inspect `memory_validation` as retrieval evidence,
separately from independent task-outcome checks.

`not_started` reports a recognized rejection; `uncertain` requires inspecting
saved runs and artifacts before any new submission. There is no automatic retry
or durable idempotency key for turns. A provider completion receipt is not an
artifact acceptance test. See [specialist deployment](specialists.md).

## Useful experiments

| Use case | Exercise | Evidence of success |
| --- | --- | --- |
| Project assistant | Inspect a supplied project, identify next actions, maintain a task file | Correct source references and an updated artifact |
| Coding helper | Diagnose a small failing program, repair it, run its checks | Reproduced failure, reviewed diff, passing behavior |
| Research librarian | Research a question and save a cited draft to knowledge | Recoverable document, dated sources, uncertainty retained |
| Personal continuity | Recall an agreed decision in another session after restart | Correct journal ID, no invented details |
| Recurring assistant | Create a paused report task, run it manually, inspect its result | Saved schedule, output file, completed receipt |
| Learning from correction | Correct a remembered fact and ask again in a new session | Current fact returned; superseded evidence handled |
| Preference learning | Review a real explicit owner preference in a dry-run dream | Exact human quote; no adoption of assistant claims |
| Resilient worker | Interrupt a test run or temporarily disable an integration | Honest incomplete status and safe recovery |
| Procedure improvement | Turn a repeated successful workflow into a reusable skill | Before/after evaluation on a new task, persistence after rebuild |

Email, calendar, messaging, browser control and desktop actions require separately
configured tools and credentials. This repository does not inherit the tools of
the Codex chat supervising it. Coding/research specialists must be validated with
their actual configured routes. A reachable model is not proof of these abilities.

## Evaluation loop

1. Give one realistic task with an observable outcome. Preserve the original
   prompt, session ID, run ID and produced artifact.
2. Review correctness, completion, tool choices, unnecessary questions, latency,
   memory quality and recovery behavior. Separate claims from verified actions.
3. Classify the gap: ambiguous task, missing integration, prompt/skill issue,
   model limitation or runtime defect. Prefer the smallest change that addresses
   the demonstrated cause.
4. Re-run the failing scenario and a nearby unfamiliar task. A memorized answer
   does not establish improved general capability.
5. Test from fresh state as well as the learned installation. Keep reusable
   prompts, skills, code and checks in source; keep personal context out of Git.

## Candidate engineering work

These are questions to validate through use, not claims of implemented features:

- Per-turn locking for a persistent chat client, so an idle conversation does not
  prevent scheduled work.
- Explicit message origin (human, operator, automated task), to keep test and
  relay prompts from becoming human preference evidence.
- A tool availability/status view and clear failures when optional integrations
  are not configured or stop working.
- Durable task progress, cancellation and resumable checkpoints for work longer
  than the current blocking request deadline.
- Runtime usage accounting and storage retention; the model catalog currently
  uses zero pricing values, which do not establish zero inference cost.
- Backup/restore and reboot qualification for unattended operation. Docker
  restart policy alone does not test recovery or keep a sleeping laptop active.
- A procedure/code improvement loop that proposes a patch, evaluates it against
  failures and independent cases, and supports review, deployment and rollback.
  Current dreaming updates evidence and preferences; it does not train model
  weights, install skills automatically or rebuild its running image.

## Initial live findings

The first local exercises demonstrated both useful behavior and meaningful
failures. Preserve failed attempts when evaluating improvements:

- The agent initially omitted a requested trailing newline, misread a byte count,
  and described a rejected memory correction as successful. A corrective prompt
  repaired the file and superseded the old record. Independent file and journal
  checks confirmed the repair persisted after rebuild.
- A new two-line file task passed exact-byte verification and was recalled through
  memory in a fresh conversation. It still used many unnecessary tool calls.
- A separate fresh-session recall returned malformed tool markup as final text.
  Later successful recall does not erase that failure or establish reliability.
- A paused scheduled task could be created and dispatched. Its completed receipt
  did not establish exact artifact correctness: the output omitted a newline.
  A revised task with an explicit Python write/assert procedure produced the
  correct file. This demonstrates coached recovery, not general reliability.
- Reflection returned malformed JSON and failed without applying changes. The
  runtime now permits one tool-free regeneration inside the original deadline,
  retains both attempts, and validates the result before any changes.
  The next live dry run returned valid JSON with no proposals; the profile stayed
  unchanged. The retry branch is covered by deterministic regression tests.

These findings motivated assertion/correction guidance, a CLI parsing repair,
read-only observation and bounded reflection recovery. They also establish a
priority for subsequent work: evidence-backed task completion and more consistent
model/tool behavior. Email/calendar/browser integrations, specialist coding and
unattended reboot/soak behavior need their own qualification.
