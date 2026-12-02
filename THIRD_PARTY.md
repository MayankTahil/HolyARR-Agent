# Third-party components

This repository is licensed under PolyForm Noncommercial 1.0.0 (see LICENSE).
It builds on the third-party components below. Preserve publisher notices if
distributing packages.

- [Original Pi](https://github.com/earendil-works/pi)
- [Pi Herdsman](https://github.com/boadij/pi-herdsman)
- [Letta Code](https://github.com/letta-ai/letta-code)
- [Graphiti](https://github.com/getzep/graphiti)
- [Neo4j Community](https://github.com/neo4j/neo4j)
- [Sentence Transformers](https://github.com/huggingface/sentence-transformers)
- [OpenKnowledge](https://github.com/inkeep/open-knowledge), GPL-3.0-or-later;
  installed as a separate service, with its publisher's package notices.
- [Claude Code](https://code.claude.com/docs/en/overview), proprietary distribution.
- [Moby security profiles](https://github.com/moby/profiles), Apache-2.0;
  the adapted optional seccomp profile retains its license and exact provenance
  in `deploy/MOBY-LICENSE` and `deploy/codex-seccomp-source.json`.
- [Codex CLI](https://github.com/openai/codex)

The specialist launcher follows the existing integration and the official
[Codex non-interactive interface](https://learn.chatgpt.com/docs/non-interactive-mode)
and [custom-provider configuration](https://learn.chatgpt.com/docs/config-file/config-advanced).
Dependencies and models are downloaded from their publishers at build/first use.
Package locks, the Python lock, image pins and embedding revision identify versions.
No model weights, original runtime data or private credentials are committed.

Gemini CLI integration uses the official [google-gemini/gemini-cli](https://github.com/google-gemini/gemini-cli), Apache-2.0, pinned to 0.64.0 in the package lock. Its package retains publisher notices.
