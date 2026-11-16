#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
export LLM_BASE_URL=http://mock-llm:8000/v1 LLM_MODEL=fixture-model LLM_API_KEY=fixture
export MEMORY_TOKEN=testing-memory-token-0000000000 AGENT_API_TOKEN=testing-agent-token-00000000000
export NEO4J_PASSWORD=testing-neo4j-password AGENT_PORT=18787
export CLAUDE_API_KEY= CODEX_API_KEY= PERPLEXITY_API_KEY=
export LLM_COMPAT_JSON='{}' LLM_AUXILIARY_JSON='{}' LLM_REASONING=false LLM_THINKING=off
compose() { docker compose --env-file /dev/null -p agent-smoke -f compose.yaml -f tests/compose.smoke.yaml "$@"; }
# The isolated synthetic stack must not share production volumes or credentials.
trap 'compose down -v --remove-orphans' EXIT INT TERM
compose up -d --build --wait
compose exec -T agent python3 - < tests/smoke.py
compose exec -T agent claude --version
compose exec -T agent codex --version
compose exec -T agent python3 -c 'from agent_runtime.configure import initialize; from agent_runtime.turns import pi_command; import subprocess; initialize(); subprocess.run(pi_command()+["mcp","list"],check=True)'
