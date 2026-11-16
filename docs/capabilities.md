# Capabilities and reviewed extensions

Milestone 3 adds a narrow JSON webhook contract and a reviewed skill lifecycle.
The single-owner architecture, journal, Letta and Graphiti remain in place.
This is not a general plugin marketplace or blanket authority to add services.

## Discover and use

Bilbo's `capability_control` lists active tool names, reviewed skill versions and
configured connectors. These are availability declarations, not successful health
checks. Use `specialist_control` status for provider configuration; execute a
bounded workflow to qualify an integration. An unknown connector fails explicitly.
The built-in [capabilities skill](../pi/skills/capabilities/SKILL.md) explains usage.

## Operator-configured JSON webhook

The memory service holds `/data/connectors.json` and `capabilities.sqlite3` in its
own volume. The agent's `/data` is a different volume and has no connector key.
No Docker socket is mounted into the agent. A host operator supplies an exact HTTPS
URL and private bearer token; the [example](../deploy/connectors/example.json)
contains placeholders. Configure only a destination the owner has authorized.
Copy the reviewed private file from the selected Docker-host checkout without
putting credentials in prompts, Git or command-line arguments:

```sh
# private/connectors.json must contain real operator settings, mode 0600.
cat private/connectors.json | docker compose exec -T memory python3 -c \
  'import sys; from pathlib import Path; from agent_runtime.configure import private_write; private_write(Path("/data/connectors.json"),sys.stdin.read())'
./agent capability list
```

Replacing this file replaces the connector list, so preserve existing entries.
Changes apply on the next request. HTTPS is required; explicit HTTP is supported
only for IP-literal loopback test receivers. Redirects are refused. The adapter
injects the key in an Authorization header and never returns provider bodies.

The agent proposes a connector, request key and JSON object (at most 16,000 bytes).
The saved digest binds the destination, method, payload and credential revision.
Reusing a request key for different content fails. Review the actual saved payload:

```sh
./agent capability inspect --id REQUEST_KEY
./agent capability approve --id REQUEST_KEY --digest EXACT_REVIEWED_DIGEST --ttl 300
```

Approval lasts at most one hour and has no HTTP/tool equivalent. The agent then
executes the saved ID/digest. Extra execution fields, a changed payload under the
same key, changed configuration, expired approval or a different digest fail.
The database claims an approved action as `sending` before network dispatch.
Concurrent/repeated execution returns its existing receipt and never sends again.
A crash in that interval leaves `sending`; transport failures leave `uncertain`.
Inspect the receiver before choosing any new action. This is an at-most-once
attempt contract, not exactly-once delivery or guaranteed completion.

`accepted` records HTTP 2xx. `effect_verified` remains false until an independent
checker establishes the intended result; the adapter never makes that claim.
Receipts survive memory-container recreation. The boundary protects this adapter's
credential and approval path, not every tool: an owner-level host developer can
change it, and the agent still has its existing shell/specialist capabilities.

## Review, activate and roll back skills

Prepare a directory containing SKILL.md and referenced UTF-8 source (1–64 files,
128 KB per file, 512 KB total). Review every listed file and verify behavior. File
paths must be relative, with no links or traversal; frontmatter uses a plain name
and one-line description. Binary assets are outside this initial bundle format.
The [work-log example](../examples/skills/worklog-summary/SKILL.md) includes an
executable decimal calculation and source hash for independent artifact checks.

From the selected Docker-host checkout:

```sh
./agent skills inspect /absolute/path/to/skill
./agent skills install /absolute/path/to/skill --sha256 EXACT_REVIEWED_DIGEST
./agent skills list
./agent skills rollback --name SKILL_NAME --sha256 PREVIOUS_REVIEWED_DIGEST
./agent skills disable --name SKILL_NAME --sha256 CURRENT_DIGEST
```

Installation takes the ordinary-turn lock, stores an immutable-by-convention
content-addressed version under `/data/reviewed-skills`, and atomically activates
its link under `/data/pi/skills`. Pi 1.1.0 follows this link; a new turn loads the
active version. No blanket project trust is enabled. Existing unmanaged skills
are not overwritten. Prior versions and activation receipts are retained;
`disable` removes only the active link, allowing later reactivation.

Catalog/activation verify current bytes against the reviewed digest. This detects
drift; it is not a tamper-proof boundary against the agent that owns the volume.
Scripts run with the agent's existing authority. Skills cannot grant connector
approval or enlarge a specialist's sandbox. Self-authored candidates still need
operator review; automatic adoption is reserved for Milestone 6.

## Qualify

`tests/test_capabilities.py` checks real local HTTP effects, credential withholding,
changed payload/destination/key, expired or unavailable approval, redirect refusal,
concurrent execution and uncertain-state replay prevention. `tests/test_skills.py`
checks reviewed bytes, traversal, links, unmanaged collisions, persistence,
rollback, disable/reactivation and unfamiliar decimal/Unicode fixtures.

For a selected, authorized sandbox with paused background work:

```sh
python3 tests/check_capabilities_live.py --root /absolute/path/to/sandbox \
  --project COMPOSE_NAME --follow --lifecycle
```

The harness uses unique synthetic sessions, a loopback receiver inside memory,
a generated credential that stays there, and an independently checked CSV artifact.
It grants approval only for that local fixture. `--lifecycle` recreates only agent
with existing volumes, checks identity/history and repeats skill use after a
version change and rollback. Without it, persistence across recreation is not
qualified. The receiver is removed in cleanup; successful tests disable their
unique test skill while retaining version evidence. Interrupted/failed tests may
leave a reviewable skill or proposal; inspect receipts before cleanup or retry.
Raw trial evidence remains private. See the [journal](development-journal.md) for
actual tested commits and retained failures.
