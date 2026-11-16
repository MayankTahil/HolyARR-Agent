---
name: dreaming
description: Run, schedule, configure, inspect and reverse the agent's background reflection, personalization and memory pruning.
---

Use `dreaming_control` to do the requested work. First inspect `status` when
changing existing settings; preserve settings the user did not ask to change.

- `run` starts an asynchronous, separate original-Pi instance; `dry_run: true`
  returns proposals and prune candidates without applying them.
- `configure` accepts any subset of the documented settings. Schedule is five-field
  cron (minute hour day month weekday, Sunday=0), supporting `*`, ranges, lists and
  steps, plus an IANA timezone such as `America/Los_Angeles`.
- `enabled` controls scheduling; a manual run works even when scheduling is off.
- `apply_experiences`, `apply_personalization`, `prune_enabled`, `archive_after_days`,
  `retain_minimum`, `max_sources`, `max_proposals`, `max_profile_entries`,
  `timeout_seconds`, `project` and `dry_run` are independently configurable.
- `profile` returns remembered preferences. Use `remove_preference` or
  `restore_preference` with its ID. Current requests override remembered preferences.
- `undo_pruning` takes a `run_id`. It restores archived records and pins them
  against repeated automatic pruning. Later conflicting changes require review.

Examples:

“Dream every night at 2:30 in Los Angeles, keep at least 100 memories, and archive
unpinned memories older than 120 days.” → configure schedule `30 2 * * *`, timezone
`America/Los_Angeles`, retain_minimum 100, archive_after_days 120, enabled true.

“Show what you would learn without changing anything.” → run with dry_run true,
then inspect status until the returned run is completed or failed.

Explain which evidence supported a change. Inferred experiences are hypotheses;
personalization requires exact explicit human text. Never claim model training,
weight changes, perfect factual accuracy or complete historical coverage. The
service reviews bounded inputs, skips tool output and archives instead of deleting.
