# pi-cowboy evaluation

Recommendation: evaluate Cowboy as an optional coding-worker layer after the
baseline assistant and its existing serial delegates are qualified. The assistant
should retain responsibility for user context, task outcomes, memory and adoption
of improvements. See [field testing](field-testing.md) for the broader lab plan.

Reviewed upstream source at `ae10add0fbe4cf695b31f203fab75a78e51f8fa3`
(manifest version 0.14.1), without installing or executing it.

Cowboy is a candidate for an optional coding-worker layer: parallel tasks,
individual Git worktrees, steering, concurrency limits, branch merging and
cleanup. It does not replace the assistant's memory or scheduling services.
Perplexity can remain behind the existing research adapter.

The current `pi-delegate` adapter already invokes real Claude Code and Codex
runtimes with bounded execution, configured gateways and saved results. Cowboy's
additional value would be managing several independently editable worktrees and
steerable workers. It is most relevant when implementing tools, skills and code
changes; ordinary memory recall and personal scheduling benefit less directly.

Integration work is required:

1. Its extension activates inside Herdr and a Git repository. This deployment
   launches Pi directly, and its default workspace is an ordinary directory.
2. Cowboy requires Node >=24.20.0; the main runtime pins Node 22.23.3.
3. Cowboy stops tracking workers on parent-session shutdown while Herdr panes
   may continue running. Our API launches an ephemeral parent per turn. A stable
   worker supervisor and durable completion handoff need design and testing.
4. Its harness launchers need our gateway/model configuration and permission
   behavior qualified independently; installing a CLI is not sufficient.
5. Copy-on-write materialization can copy ignored files, including `.env`.
   Use credential-free source checkouts and explicit runtime credentials.
   Verify filesystem support instead of assuming Mac APFS behavior inside Docker.
6. Worker findings must not become human preferences. Initially let the parent
   review findings and decide what to retain in experience memory.

A focused trial would use one implementer and one reviewer on a disposable source
repository. Check isolated edits, real tests, review, merge, cancellation, parent
restart, interrupted workers and cleanup. Compare with the existing serial
delegate before making Cowboy part of the baseline.

Self-improvement should produce an evaluated patch or skill, with versioned
adoption and rollback. It is not currently automatic code deployment or training.

Sources: [Cowboy package](https://pi.dev/packages/pi-cowboy),
[reviewed source](https://github.com/electric-dragon-80000v/pi-cowboy/tree/ae10add0fbe4cf695b31f203fab75a78e51f8fa3),
[runtime architecture](architecture.md), [scheduling](scheduling.md),
[reflection](dreaming.md).
