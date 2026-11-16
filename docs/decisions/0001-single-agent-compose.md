# ADR 0001: Single-agent Compose extraction

Status: implemented.

The owner requested the workspace-agent stack without the split Surface session
and ACL infrastructure. Preserve original Pi and its durable memory and knowledge
systems; package lifecycle and dependencies in Compose. Keep an authenticated
terminal/API service for one owner. Use explicit optional specialist credentials.

Retain SQLite as the authoritative experience journal, Letta native verified
projection, Graphiti/Neo4j and CPU embeddings. Keep OpenKnowledge separate from
experience memory. Retain compatible pinned versions from the source baseline.
Compose/exec replaces Herdr and systemd rather than running a host init system
inside containers. Herdsman remains opt-in.

The owner additionally requested cron-like pruning/dreaming controlled by the agent.
A dedicated scheduler service launches another Pi instance, validates evidence,
persists experiences/preferences and archives old unpinned records reversibly.
No Surface routing dataset, LoRA training or weight modification is implied.

Consequences: this is suitable for one trusted owner. The main agent can access
its runtime credentials and mounted workspace. External inference still needs
provider-specific qualification. The synthetic smoke endpoint verifies integration,
not model quality. New features must not recreate the removed Surface ACL broker.
