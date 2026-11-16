# Independent capability evaluation

Milestone 1 separates an agent's completion claim from a host evaluator's checked
outcome. Run from the maintained source checkout against an explicitly selected
sandbox. The target can run an older image; this command does not rebuild it.

```sh
./agent interrogation --list
./agent evaluate run --root /absolute/path/to/sandbox --project COMPOSE_NAME --follow
```

Use Python 3.11+ and Docker on the host. Reflection must be paused, scheduled jobs
disabled and the agent idle. The command checks Compose ownership, loopback port,
core health and background state before sending synthetic operator requests.
It creates unique test sessions, memory projects and `/workspace/.agent-eval/`
fixtures. It retains this evidence; it does not delete memories or sandboxes.
Keep this qualification sandbox separate from personal use. Operator attribution
is recorded by the evaluator and in prompt text; server-enforced origin metadata
and exclusion of all operator sessions from future dreaming remain future work.

Attach with `interrogation COMPOSE_NAME` to follow Conversation and Evidence. The
`--follow` option changes the selected sandbox's private workbench selection.
Avoid sending competing turns during a batch. The host lock excludes other
instances of this evaluator; it does not reserve the API against human clients.
A rejected or uncertain request is never automatically replayed. Subsequent work
stops after collection/transport errors. Inspect private receipts before deciding
whether to start a new batch, which always has new IDs and keeps the old results.

## Cases and evidence

| Case | Independent check |
| --- | --- |
| Checklist | Exact output bytes, preserved input hash, bounded completed trace, no memory write tool calls |
| Correction | SQLite original is superseded, exactly one correct active replacement, explicit supersedes tool argument, no observed wrong-project call/record |
| Resumed recall | First establish old context; supersede the fixture through an operator write; resume the same session; require fresh tool evidence and current record ID/result |
| Silent write | Deterministic fault test supplies success claims but no artifact; acceptance must fail |

Default: two input variants, six main scenarios plus two initial recall turns
(eight model turns if preconditions succeed). `--variants 3` also exercises empty
checklists. The alternate fixture includes mixed states, Unicode and literal
brackets. These are reusable variations, not a statistically representative or
secret benchmark. The external correction uses the normal journal transaction,
with auxiliary projections disabled for operator fixture setup. Agent writes
continue through normal tools. This isolates authoritative journal behavior;
it does not qualify derived graph/Letta retrieval or a second model's correction.

The independent grader never treats `status: verified` in a model-written memory,
a successful tool response, or a confident final answer as sufficient proof.
Execution is `completed`, `not_started`, or `uncertain`; validation is `passed`,
`failed`, or `unverified`. Only completed work with all required checks passed
receives `verified`. Missing evidence and checker errors produce `blocked`.
Failed model behavior is an expected evaluation result, not a reason to weaken
the grader or coach the model before recording its baseline.

## Receipts and comparisons

Private output goes under the evaluator checkout's `private/evaluations/`, with
owner-only files. Requests, turns, selected tool evidence, observations and
per-task outcomes accompany `report.json`. The normal interaction helper also
retains its receipt under the target checkout. No raw trace export is committed.
The trace collector omits hidden reasoning and unrelated tool bodies; it keeps
bounded observable tool calls/results, parent usage, and a source trace hash.
Arbitrary free text is not guaranteed secret-free; receipts remain private.

Reports pin evaluator Git revision, dirty state and exact checker source hashes,
runtime checkout revision, container images/start times, model settings and prompt
hashes. The checkout revision alone does not prove image contents: sampled runtime
hashes and image IDs are separate evidence. Parent token counters are not a total
cost estimate; auxiliary/delegate usage is not measured by this suite.

```sh
./agent evaluate compare private/evaluations/BEFORE/report.json \
  private/evaluations/AFTER/report.json
PYTHONPATH=src python3 -m unittest discover -s tests -p 'test_evaluation.py' -v
```

Comparison requires identical checker fingerprints and task sets. A previously
verified case becoming failed or blocked is a regression. Different suite editions
must be rerun on both candidates. Exit 0 means all checked outcomes verified,
1 means failures/blocked outcomes or a batch qualification error, and 2 means
command/preflight failure. A post-run target change invalidates batch qualification
even if individual artifacts passed. This is cooperative diagnosis, not a hardened
adversarial sandbox or general proof that no unrelated side effect occurred.

See the [development journal](development-journal.md) for dated findings and
commit-pinned evidence. Runtime enforcement of these checks and feeding trusted
results into dreaming are later milestones.
