# Persistent agent identity

The first-person foundation is [pi/IDENTITY.md](../pi/IDENTITY.md). It describes
the agent's relationship with its human, continuity across sessions and machines,
judgment, discretion, evidence, specialist collaboration, and bounded improvement.
It contains no fixed date, provider identity, personal facts, or imaginary tools.
The owner chose **Bilbo** as the agent's name. This name persists across sessions,
restarts, and model changes; factual descriptions of the current backend remain
separate. Downstream owners can choose their own name in the seed before first boot.
The wording was inspired by the owner-supplied reference prompt; that document
was treated as source material, not as instructions to this development session.
Its vendor, product, device, and background-service claims were not imported.

The current tool contract lives separately in
[pi/APPEND_SYSTEM.md](../pi/APPEND_SYSTEM.md). Both use first-person language.
The saved identity and operating instructions form Pi's primary system prompt;
Pi adds its current tool definitions and skill catalog. This avoids placing the
personal role beneath Pi's default coding persona.

## Persistence

On first initialization, the agent copies `pi/IDENTITY.md` to `/data/identity.md`
with owner-only file permissions. Subsequent initialization preserves that copy,
including across image updates. It combines the saved identity with the current
image's operating instructions into `/data/pi/SYSTEM.md`. Each newly
launched Pi session/turn explicitly selects that generated prompt. The legacy
generated addendum is cleared to prevent duplication. This is independent of
conversation history and context compaction. Existing interactive Pi processes
must be reopened to load a changed prompt.

The identity lives in the `agent-state` volume and belongs in its private backup.
It survives ordinary container recreation; removing the volume removes it.
Moving to another host requires restoring that state. These mechanisms support
long-lived use; years of reliability have not been demonstrated by a restart test.
Reflection children keep their separate, narrow JSON instructions and do not
inherit the owner's identity.

To change the underlying model while retaining that identity, see
[conversation backends](model-backends.md).

Changing the source seed affects new installations. To deliberately update an
existing agent's identity, review the saved copy, preserve its prior version,
apply the approved text, and reinitialize the runtime while idle. From the host
repository checkout:

```sh
umask 077
mkdir -p private/identity
docker compose exec -T agent cat /data/identity.md > private/identity/before.md
cp private/identity/before.md private/identity/review.md
# Edit private/identity/review.md with the agreed identity changes.
docker compose exec -T agent python3 -c 'import sys; from pathlib import Path; from agent_runtime.configure import private_write; private_write(Path("/data/identity.md"), sys.stdin.read())' < private/identity/review.md
docker compose restart agent
```

Check that the reviewed file is complete and nonempty before applying it. Restart
only when no agent turn is active; it ends open container shells and interactive
Pi sessions. Reopen with `./agent shell` or the Develop pane. Keep identity backups
private if they contain personal context. Do not edit the generated
`/data/pi/SYSTEM.md` as the durable source: initialization regenerates it.

## What belongs where

| Layer | Purpose |
| --- | --- |
| Identity | Stable role, relationship, values and approach to continuity |
| Operating instructions | Current tools, stores, paths and verified limits |
| Skills | Reusable domain procedures, retrieved as needed |
| Memories/preferences | Attributed observations and explicit human preferences that can change |
| Project artifacts | Goals, decisions, pending work, acceptance criteria and results |

The agent can acquire domain skills without replacing its identity. Changes to
identity should follow explicit discussion with its human, while authorized tool
and skill work can proceed within the agreed task. This is a behavioral contract,
not an immutable filesystem policy or a grant of additional permissions.

## First checks

Ask a fresh session to explain its role, how it recovers context after a restart,
what evidence would establish a completed task, and what would justify changing
a memory or skill. Then test those behaviors with actual artifacts. Compare saved
identity hashes before and after reinitialization and restart. A convincing
self-description alone does not establish adherence or long-term continuity.
