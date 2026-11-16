# Lightweight scheduled agent tasks

Use the `scheduling` skill through ordinary conversation, or the `schedule_control`
tool directly. This runs inside the existing `dreamer` container with no additional
Python/npm dependency or infrastructure. Dreaming has its own `dreaming_control`
settings; pausing one does not pause the other.

The terminal command is `./agent schedule '<JSON request>'`. Internally it calls
`POST /v1/tasks` with the service bearer token over the private Compose network.
Calling `./agent schedule` without arguments lists tasks.

For work spanning sessions, [durable goals](goals.md) add checkpoints, explicit
memory scope, goal-linked dispatch keys and separate review/local delivery receipts.
Goal-linked create/run require a stable `request_key`; other task behavior below
describes legacy unlinked tasks unless the goal guide states a stronger condition.

## Controls

| Action | Fields | Result |
| --- | --- | --- |
| `create` | `task`: name, prompt, schedule; optional timezone, enabled | Saved task with ID |
| `list` | none | Tasks, active run and waiting count |
| `update` | `id`, partial `task` | Updated task |
| `pause` / `resume` | `id` | Disable / enable scheduled starts |
| `delete` | `id` | Remove definition and cancel pending runs |
| `run` | `id` | Queue a manual run, including for a paused task |
| `history` | optional `id` | Latest 20 receipt summaries |
| `result` | `run_id` | Receipt and saved answer |

```json
{"action":"create","task":{"name":"Weekly review","prompt":"Read /workspace/project and default-project memories. Save a concise, evidence-linked weekly report to /workspace/reports/weekly.md. Do not publish it.","schedule":"0 9 * * 1","timezone":"America/Los_Angeles"}}
```

Names are 1–80 characters; prompts are 1–16,000 characters. Prompts must fully
specify the work, paths, constraints and expected output; the new session does not
inherit the conversation that created it. It does retain the ordinary agent's
memory tools, skills, workspace and current personalization. Store no credentials
in task prompts. Task execution uses the main backend and can incur inference
charges, including optional specialists when the task invokes them.

Schedules use five cron fields (minute, hour, day of month, month, weekday) and
an IANA timezone, default `UTC`. Sunday is `0`; numeric lists, ranges, wildcards
and steps are supported. Examples: `0 */6 * * *` every six hours, `0 9 * * 1-5`
weekdays at 09:00, `30 2 * * *` daily at 02:30. When both day-of-month and weekday
are restricted, either may match. Named months/days, seconds, `@daily` aliases
and one-shot reminders are outside this small interface.

## Execution and recovery

- Poll every five seconds. Persist the matching local minute and queued prompt
  snapshot together. There is no replay of missed cron minutes after downtime.
  A nonexistent daylight-saving minute is skipped; a repeated minute with a
  different UTC offset can run twice. Use UTC for a fixed cadence.
- Run one queued task at a time. The main turn lock also prevents overlap with
  terminal and HTTP sessions. A terminal chat holds that lock while open.
- Use a fresh saved `scheduled-…` Pi session for every execution. Other task
  histories remain available through the result API, memory and workspace.
- Retry HTTP `409` (the main agent is busy) every 30 seconds for up to ten minutes
  from enqueue. Then record `skipped_busy`. Slow or blocked work can delay others.
- Never automatically retry other errors: a tool may have already made a change.
  A lost response is `failed_unknown`; an unfinished running marker becomes
  `interrupted_unknown` after restart. Inspect the saved session/workspace before
  choosing to run the task again. This is not an exactly-once transaction with
  external tools.
- Editing or pausing cancels waiting scheduled copies of the earlier brief.
  Explicitly queued manual runs retain their original prompt. Deleting cancels
  all waiting runs. None of these controls stops an already executing turn.
- Keep at most 50 task definitions, 32 waiting runs and 200 finished receipts.
  A full queue skips the matching slot and records `last_error` on the task.
  Answers retain up to 20,000 characters; the complete Pi session remains in
  agent state. Full transcript/trace storage needs separate retention management.

State lives in `dream-state:/data/tasks.json`, written privately through atomic
replacement. Compose starts this service after the agent API is healthy.
The saved result includes the actual agent run/session IDs for inspection.
`completed` means the agent returned a final answer; it does not independently
verify the requested artifact or external outcome. Inspect the evidence and output
before treating a task as successful.
Scheduling is authorization to run the saved brief; it does not itself configure
email, chat delivery or another notification channel. Specify such delivery only
when the relevant tool is configured and the owner has authorized it.
