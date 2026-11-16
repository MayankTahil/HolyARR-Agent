---
name: goals
description: Persist a long-running goal, resume its checkpoints across sessions, link scheduled work, and inspect execution, review and local inbox receipts.
---

Use goal_control for commitments that span turns; use schedule_control to execute
bounded steps. Inspect list/get before creating another goal. A goal is durable
state, not a continuously running model or permission to act beyond the brief.

Create with goal {id, name, objective, success_criteria, memory_project}. Choose a
stable ID and an explicit memory project. Reusing the ID with identical content
returns the existing goal; changed content is rejected. Do not store credentials.

Save progress with checkpoint: id, expected_revision from get, stable request_key,
and checkpoint {summary, next_step, evidence, status}. Evidence is up to eight
artifact/record references, not a verification claim. During a scheduled goal run,
include the supplied run_id. Status is active, blocked or ready_for_review; only
host review can mark complete. On a revision conflict, inspect current state and
reconcile before making a new update. Do not overwrite newer progress.

During scheduled work, use the supplied checkpoint call skeleton. Save that run's
progress even when input is unchanged; omit signal to stay quiet. A new run needs
a new checkpoint request_key because run_id is part of the content. Only identical
retries reuse a key. Keep request_key outside checkpoint; confirm the tool accepted
the update before claiming it saved. Keys are at most 64 characters.

Create a schedule with task.goal_id and a stable request_key. Keep a complete,
bounded prompt and explicit timezone. Set enabled:false for manually stepped work;
schedule_control run needs id and a new request_key for each intentionally new step.
Reusing a run key returns the same receipt, including after restart. Each run uses
a fresh session with the latest saved checkpoint and the goal's bound memory scope.

When something meaningful changes, checkpoint may include signal {key, text}.
Use the same key/text for the same event; omit signal for a no-change result.
Signals appear in the local inbox only after the linked execution returns. They
do not configure email or messaging, prove the human read an update, or independently
verify its content. Inspect inbox for delivery status and history/result for execution.

Pause/resume/cancel require id and expected_revision. Pause cancels waiting goal
runs but cannot stop an accepted turn or undo effects. An interrupted/uncertain
run blocks new goal dispatch until the operator inspects evidence and reconciles
it; never change request keys just to bypass uncertainty. Report the saved run and
session IDs. Host review, reconciliation and inbox acknowledgement use the separate
operator path; this tool cannot grant them. External actions still use their own
configured capabilities and exact approvals.
