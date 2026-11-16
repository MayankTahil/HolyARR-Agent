#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
PYTHONPATH=src python3 -m unittest discover -s tests -v
npm run typecheck
node --experimental-strip-types tests/response-prompt-checks.ts
sh scripts/test-memory.sh
sh -n agent scripts/check.sh knowledge/entrypoint.sh 'terminal/Agent Workspace.command' 'terminal/Agent Lab.command'
LLM_BASE_URL=http://example.invalid/v1 LLM_MODEL=test MEMORY_TOKEN=testing-memory-token-0000000000 \
AGENT_API_TOKEN=testing-agent-token-00000000000 NEO4J_PASSWORD=testing-neo4j-password docker compose config -q
