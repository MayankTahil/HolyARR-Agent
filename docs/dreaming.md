# Dreaming, pruning and personalization

The agent's `dreaming` skill calls `dreaming_control`. There is also an operator
interface: `./agent dream '<JSON request>'`. All configuration persists in
`dream-state:/data/dreaming/config.json`. Environment defaults seed that file only
on its first creation; subsequent changes go through `configure`.

| Setting | Default | Meaning |
| --- | --- | --- |
| enabled | true | Run scheduled jobs; manual runs remain available when disabled |
| schedule | `0 3 * * *` | Five-field cron; lists, ranges, steps and wildcards |
| timezone | UTC | IANA timezone; weekday 0 is Sunday |
| dry_run | false | Compute proposals without recording, profiling or pruning |
| project | default | Experience-memory namespace |
| apply_experiences | true | Record validated experience proposals as hypotheses |
| apply_personalization | true | Retain literal explicit human preferences |
| prune_enabled | true | Archive eligible old unpinned memories |
| archive_after_days | 90 | Minimum age for automatic archiving |
| retain_minimum | 100 | Minimum active records retained in the namespace |
| max_sources | 40 | Bounded number of conversation/memory records to review |
| max_proposals | 8 | Maximum model proposals and archive operations per run |
| max_profile_entries | 20 | Maximum stored explicit preferences |
| timeout_seconds | 300 | Reflection-child deadline |

## Pipeline

1. Acquire recent saved user/assistant messages and active journal records. Tool
   outputs are excluded. Scheduled task briefs are tagged as automated evidence
   and cannot establish human preferences. Review up to 30 recent session files, 256 KiB from each,
   at most 2,000 characters per source, and a total evidence bundle under 40,000
   JSON characters. This intentionally does not read unlimited history.
2. Start a separate original-Pi process and session, using the same configured LLM.
   Disable tools, extensions, skills and MCP in that child. It returns proposals.
3. Validate types, bounds, exact source IDs and literal quotation matches.
   Preference evidence must come from a human message and contain explicit
   preference language. Assistant and journal text cannot supply personality rules.
   Malformed JSON or the wrong top-level schema gets one tool-free regeneration
   attempt within the original reflection deadline. Both child run IDs and
   validation outcomes remain in the receipt. No changes are applied before a
   valid response; a second failure ends the run without pruning.
4. Record experience proposals as **hypotheses**, retaining evidence and stable
   retry keys. Store literal user preference quotes, not the model's paraphrase.
5. Archive bounded old unpinned records. Preserve original content, source IDs,
   generation controls, minimum active count and reversible operation receipts.
6. Save the run outcome and processed-source checkpoint. The next ordinary Pi turn
   gets at most 20 active preferences / 8,000 serialized characters. Current user
   instructions take precedence. Review receipts to see partial outcomes on failure.

The scheduler checks every 20 seconds. It persists its minute slot before launch,
does not overlap its own runs, and does not replay missed slots after downtime.
On restart an unfinished receipt becomes `interrupted`; partial journal writes
remain idempotent on retry. A model failure does not trigger automatic pruning.
Bounded review may omit older or long messages. Exact quotations establish source
provenance, not that a proposed lesson is true.

## Controls

```json
{"action":"configure","settings":{"schedule":"30 2 * * *","timezone":"America/Los_Angeles","archive_after_days":120,"retain_minimum":100}}
```

Other actions: `status`, `run` (optionally `dry_run`), `profile`,
`remove_preference` / `restore_preference` (with `id`), and `undo_pruning` (with
`run_id`). Run acceptance is asynchronous: inspect `status` for its final receipt.
Undo uses generation checks and pins restored records against repeated automatic
archive. A later conflicting edit requires individual review.

Pruning does not delete transcripts, private run traces, corpus Git history,
backups or graph volume files. Those need separate storage retention policy.
For a memory outside a run, the authenticated memory API also provides `catalog`,
`maintain` and `undo`; `maintain` supports archive/restore/pin/unpin/decay with a
current generation and stable request ID.

This is inference-time learning through stored context. It does not train a LoRA,
change weights, automatically install skills or grant new permissions.
