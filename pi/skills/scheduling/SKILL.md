---
name: scheduling
description: Create, inspect, edit, pause, resume, delete or run lightweight recurring agent tasks with cron schedules and saved results.
---

Use `schedule_control` for general scheduled work. Use `dreaming_control` for
memory reflection and pruning. Both use the same scheduler container.
For a durable goal, load the goals skill: task.goal_id binds its saved checkpoint
and memory scope; goal-linked create and run require stable request_key values.

1. Inspect `list` to avoid creating a duplicate task.
2. Create a task with a clear name, bounded prompt, five-field cron expression and
   IANA timezone. The prompt should fully describe the future work, relevant paths,
   constraints and expected output. It must not contain credentials. Be explicit
   about external actions and only schedule actions authorized by the owner.
3. Confirm the human-readable cadence and timezone. Do not promise a notification
   channel: results are saved here; delivery elsewhere needs a configured tool and
   explicit task authorization.
4. Inspect `history`, then `result` for a specific run, before claiming completion.

Examples:

- Every weekday at 09:00 in Los Angeles: `0 9 * * 1-5`, timezone
  `America/Los_Angeles`.
- Every six hours: `0 */6 * * *`.
- Weekly project review: prompt “Read /workspace/project and recent default-project
  experiences. Write a concise status report to /workspace/reports/weekly.md.
  Include completed work, unresolved problems and cited evidence. Do not publish.”

Actions: `create` with `task`; `list`; `update` with `id` and partial `task`;
`pause`, `resume`, `delete`, `run` with `id`; `history` optionally filtered by `id`;
`result` with `run_id`. Task fields are `name`, `prompt`, `schedule`, `timezone`,
and `enabled`. Sunday is 0. Cron supports wildcards, ranges, lists and steps.

Each execution gets a fresh saved Pi session with the normal agent tools, memory,
skills and personalization. One queued task runs at a time; the main agent's lock
also prevents overlap with interactive work. A busy agent is retried for up to ten
minutes. Other uncertain failures are not replayed automatically. Pausing/deleting
does not stop an already-running turn. Missed slots during downtime are not caught up.
This is recurring cron scheduling, not a one-shot reminder interface.
