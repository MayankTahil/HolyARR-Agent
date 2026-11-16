# Configured specialists

Bilbo uses `specialist_control` or named delegation tools to call the selected adapter for Codex, Claude Code
and Perplexity. `status` reports configuration presence without exposing keys;
it is not a live provider test. Each call gets an independent private receipt in
`/data/delegation-runs`. A provider's final answer does not prove it changed a file.
The agent must inspect artifacts and run checks. Required specialist execution
cannot be replaced by an unrequested parent edit after failure.

Read-only is the default. Authorized edits require `allow_edits: true` and a
workspace within `/workspace`. Claude receives Read/Glob/Grep and optionally
Edit/Write; it receives no Bash or MCP tools. Codex uses its read-only or
workspace-write sandbox, never a bypass flag. Native conversation resumption is
not implemented. A brief contains only the scoped task and required context.

## Codex inside Docker

Pinned Codex 0.162.1 uses bubblewrap for its Linux sandbox. Some Docker hosts deny
the namespace operations needed to start it. The adapter performs a local sandbox
preflight before spending a model request, and fails with a durable receipt if
the preflight cannot run. Do not disable the sandbox to suppress that error.

An optional overlay supports nested sandboxing on the tested OrbStack host:

```sh
# Append to the installation's existing COMPOSE_FILE list; retain its overrides.
# Example .env value for an installation with no other override:
COMPOSE_FILE=compose.yaml:compose.codex.yaml
docker compose config -q
docker compose up -d --no-deps agent
docker compose exec -T agent python3 /app/scripts/check-codex-sandbox.py
```

This intentionally recreates **agent** when its configuration changes; it retains
the mounted identity, sessions and memory. First ensure no turn is active. Merely
attaching the developer sidecar does not enable this overlay or recreate the core.

The overlay changes only agent's seccomp profile. The profile retains Moby's
default-deny policy and adds namespace creation plus mount operations needed by
bubblewrap. `clone` is additionally allowed only with `CLONE_NEWUSER`; `unshare`
accepts only the six documented namespace flags. Capabilities remain dropped,
no-new-privileges remains enabled, and the agent still runs as node. Allowing these
syscalls expands kernel exposure compared with the default profile; Linux user
namespace checks remain necessary. The exact upstream revision, changes and
third-party license are recorded under `deploy/`. This is not an unconfined or
privileged container. Other hosts may also enforce AppArmor or kernel restrictions
and must pass the local boundary check before being considered compatible.

The no-model check verifies readable fixtures, workspace writes only in write
mode, denied writes outside the requested workspace, and denied network sockets.
It creates and removes only its own temporary synthetic directory. See Docker's
[seccomp documentation](https://docs.docker.com/engine/security/seccomp/) and the
[pinned Moby source](https://github.com/moby/profiles/tree/4b8214fc4971e06172938a1f1554ccff6647ee80/seccomp).

Native Codex/Claude login and Perplexity secure key entry use the backend
[provider connection contract](provider-connections.md). These explicitly selected
routes reuse persistent credentials while gateway mode remains available.
