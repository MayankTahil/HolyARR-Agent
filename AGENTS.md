# Working agreement

- For diagnosis, implementation assessment or refactoring, start with
  [the maintainer map](docs/maintenance.md). It routes contracts to code/tests and
  distinguishes source revisions, deployed images and independent checkers.
- Use the maintainer map's architecture checkpoints at milestone entry/close and
  before shared contract or state changes; avoid generalizing isolated failures.
- Keep this a single-owner agent. Do not reintroduce Surface ACLs or split-session brokers.
- Keep runtime state, private conversations, API keys and model weights outside Git.
- Never commit provisioned sandbox volumes, database files, session/trace exports,
  private deployment overrides, checkpoints or workspace contents. Commit reusable
  source, synthetic test fixtures and configuration examples with placeholders.
- Record adaptations in docs/architecture.md. References to the owner's private predecessor repositories were removed 2026-11-30 when this repository went public; do not reintroduce them.
- Run Python tests, TypeScript checks, and Compose validation for relevant changes.
- Test real integrations before describing them as live validated.
- Dreaming must retain source attribution, bounded inputs, receipts and reversible pruning.
- Licensed under PolyForm Noncommercial 1.0.0 (see LICENSE; decided by the owner 2026-11-30). The repository is public (owner decision 2026-11-30) — nothing secret or personal may ever be committed; do not change the license or visibility without the owner's explicit instruction.
