# Durable goals and background work

Milestone 4 adds durable goals to the existing scheduler in `dreamer`. Use the
runtime `goals` skill and `goal_control`, or `./agent goals '<JSON>'` on the Docker
host. Goals share the scheduler's atomic, synced `tasks.json` state transaction;
there is no new service. A fresh run receives the latest saved checkpoint and the
goal's explicit memory project. No model reasons continuously while idle.

## State and controls

| Control | Required fields / behavior |
| --- | --- |
| `create` | `goal`: stable `id`, `name`, `objective`, `success_criteria`, `memory_project`. Same ID/content returns the original; changed content fails. |
| `list`, `get` | `get` takes `id`; returns checkpoints, linked runs, unresolved work and review receipts. |
| `checkpoint` | `id`, `expected_revision`, stable `request_key`, `checkpoint`: summary, next_step, optional evidence references, status, run_id, signal. Same key/content is idempotent; stale revisions fail. |
| `pause`, `resume`, `cancel` | `id`, `expected_revision`. Pause/cancel cancels waiting goal runs, including manual ones. Accepted work cannot be undone. |
| `inbox` | Optional `id` filters the local goal inbox. Reading does not acknowledge it. |

Checkpoint status is `active`, `blocked` or `ready_for_review`. Only host review
can mark a goal `complete`. Terminal goals remain inspectable; use a distinct goal
for a follow-up. The objective, criteria and memory project remain fixed under a
goal ID. Evidence references are claims until independently checked.

Create a [scheduled task](scheduling.md) with `task.goal_id` and a stable
`request_key`. Goal-linked manual `run` also requires a request key. Keep
`enabled:false` for manually stepped work. Use a new key only for an intentionally
new step; a repeated key returns its original receipt. Changing a task revision
under an old run key fails. Deleting a goal-linked task retains its tombstone and
keys. Legacy unlinked tasks retain their existing behavior.

Only one run per goal can be queued/running. Each execution has a fresh
`scheduled-…` session; its ID is persisted before dispatch. The current checkpoint
is captured at dispatch, not when the task was originally scheduled. The agent
must save progress explicitly; a returned final answer does not complete a goal.
Scheduled work includes a checkpoint call skeleton with a key for that execution.
Even unchanged input gets a new progress receipt with the current run ID and no
signal. Reusing a previous run's checkpoint key is a content conflict, not a quiet
update; identical retries alone reuse keys. The model must confirm a saved receipt.
Busy-before-start responses may be retried within the existing bounded window.
Other uncertain failures block further goal dispatch, including attempts with a
new key, until operator reconciliation. Restart preserves the original run as
`interrupted_unknown`; it does not replay it.

## Verification and delivery are separate

A checkpoint can include `signal: {key, text}` for a meaningful update. Stable
keys suppress duplicates; changed text under the same key fails. Omit `signal`
for no change. A signal tied to a running execution is withheld until that run
returns. Interrupted/failed runs retain a withheld signal for inspection.

The implemented destination is a durable **local inbox**. `available` means its
record exists for the host/sidecar to read. `acknowledged` means the host operator
read and acknowledged the exact digest. Neither proves a human read it, delivery
to email/chat, or the truth of its content. There is no new external notification
channel. Existing capability approvals still apply to external actions.

`./agent goal-review` accepts one JSON argument or JSON on stdin and runs inside
dreamer. It loads a separate private operator token there; it never prints that
token. The ordinary goal tool cannot call these operations:

```json
{"action":"review","id":"report-goal","expected_revision":4,"run_id":"run-RETURNED_ID","passed":true,"evidence":"Independent checker revision and artifact hash; actual checks passed"}
{"action":"ack","id":"report-goal","notice_id":"report-goal:change-one","digest":"RETURNED_DIGEST"}
{"action":"reconcile","id":"report-goal","run_id":"run-RETURNED_ID","evidence":"Inspected original session and destination; describe observed effects and remaining uncertainty"}
```

For review, independently inspect the artifact/effect first. Review binds the
current checkpoint revision and its settled completed run. `passed:true` requires
`ready_for_review`; a failed review blocks the goal. The receipt is explicitly an
**operator attestation**, not a built-in semantic verifier. Store checker identity,
hashes and actual assertions in its evidence. Reading or acknowledging an inbox
entry does not grant completion. Reconciliation preserves the original uncertain
status and never replays work; resume or cancel is a separate explicit decision.

The ordinary agent lacks the separate dreamer credential/volume. This separation
supports the cooperative single-owner workflow; the Docker host and optional
diagnostic sidecar are trusted, and the host can modify state. It is not isolation
against a hostile administrator or a replacement for tool-specific authority.

## Persistence, bounds and qualification

State version 2 upgrades legacy tasks in place without changing existing jobs.
Back up dream-state before deploying. Downgrading scheduler code against newer
goal state is unsupported: restore a compatible code/state checkpoint together.
Retain agent state too when testing session continuity. These are affected-volume
checkpoints, not a full-stack backup/restore qualification.

Bounds: 50 goals, 50 checkpoints per goal, 500 retained goal runs and 200 inbox
signals; legacy task bounds still apply. Capacity errors are explicit and never
silently evict goal evidence/deduplication keys. Plan retention/export before
these limits are reached; unbounded multi-year storage management remains later
work. The sidecar snapshot exposes goals/inbox under `tasks`; existing terminal
panes show execution receipts, and the host can use `./agent goals` or
`./agent goals '{"action":"inbox"}'` for the detailed goal view.

```sh
PYTHONPATH=src python3 -m unittest discover -s tests -p 'test_goals.py' -v
python3 tests/check_goals_live.py --root /absolute/path/to/sandbox --project COMPOSE_NAME --follow --lifecycle
```

The live harness uses inference and synthetic files/goals/tasks. `--lifecycle`
recreates agent/dreamer retaining volumes, then deliberately interrupts dreamer
after a local marker write while letting the main turn finish. It checks no
replay, independent JSON artifacts, quiet unchanged input and digest-bound inbox
acknowledgement. No external destination is contacted for delivery. Failed trials
and fixtures remain private for inspection; do not clean or retry blindly.
See the [journal](development-journal.md) for actual qualification and limitations.
