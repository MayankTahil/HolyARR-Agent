# Context carried forward

Prepared from the source repository and the relevant saved working history:
`[Agent OS] pi-os-admin`, `[Agent OS] CPU-Pi-OS-Test`, and
`[Agent-OS] SLM Training`. The source commit is pinned in `upstream.json`.
Private transcripts, credentials, existing memories and deployment state were not
copied into this new repository. This is an architectural synthesis, not an export
of every conversation or the existing deployment's personal data.

## Decisions that matter for this extraction

1. **Original Pi owns execution.** A model endpoint alone only generates responses;
   the agent harness executes tools. Keep the actual Claude Code and Codex runtimes
   for specialized coding rather than approximating them with a chat call.
2. **One shared model does not mean one shared conversation.** The earlier workspace
   had separate Surface contexts and access controls. This distribution has one
   owner/environment and named terminal/API sessions. Surface ACL machinery is
   unnecessary here. The dreaming child has a separate bounded reflection session.
3. **Durability precedes synthesis.** Journal recording must succeed independently
   of graph/model availability. Projections need generation checks, retries and
   verifiable receipts. The native Letta transport retains its read-back/Git checks.
4. **Different stores have different purposes.** Operational experiences belong in
   the journal; derived memories in Letta/Graphiti; deliberate sources and research
   in OpenKnowledge; reusable procedures in skills; transient discussion in sessions.
5. **Evidence must retain its actor.** An assistant claim or document sentence must
   not become a user preference merely because a later reflection model repeats it.
   This implementation requires exact user evidence for personalization and labels
   inferred experiences as hypotheses.
6. **Keep interactive context small.** Prior latency work found large fixed prompts
   expensive even for short requests. Skills load on demand; profile injection and
   dreaming input are bounded. Do not add the complete corpus or memory archive to
   every prompt.
7. **CPU hosts can use managed inference.** Primary and specialist endpoints must
   be configurable independently. A model catalog entry or reachable URL is not a
   successful tool-calling test. Graph structured-output support is separate again.
8. **Make operational repairs repeatable.** Native installation previously needed
   careful runtime pinning, state paths and service wiring. This repository records
   that wiring in images, Compose, initialization and smoke tests.
9. **Memory improvement is not model training.** Prior SLM work collected reviewed
   routing examples; LoRA training was explicitly deferred. That Surface-routing
   dataset does not apply to this single-agent extraction. The new dreaming service
   rationalizes evidence and personalizes context without changing weights.
10. **Reviewable lifecycle changes.** Pruning preserves content via archive, retains
    receipts and supports Undo. The original workspace's Surface forks, sharing,
    invitations, app deployment and voice interfaces are separate product features.

## Source map

- Source `docs/architecture.md`: execution, memory and knowledge responsibilities.
- Source `docs/delegation.md`: specialist credentials, limits and completion checks.
- Source `docs/knowledge-library.md`: separate corpus and native Pi MCP.
- Source `docs/latency-optimization.md`: bounded context and measured transport behavior.
- Source `docs/memory-maintenance-operations.md`: reversible lifecycle and provenance.
- Source `docs/memory-learning-alignment-plan.md`: evidence-based preferences and
  deferred training; this repository adapts the idea to a single-agent scheduler.

The fresh CPU deployment history also confirmed that host routing and browser
presentation can live separately from the agent. Neither the private Brev gateway
nor existing host credentials are prerequisites of this repository.
