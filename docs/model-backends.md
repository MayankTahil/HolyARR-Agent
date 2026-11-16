# Changing the conversation backend

Use the portable `agent-backend` skill in the docs repository, installed locally
for Claude as `/agent-backend`. Example: “Switch to Qwen for casual chat, preserving
my current conversation.” Its canonical helper runs on the Docker host.

## Guarded switching

```sh
./agent backend status
./agent backend models --filter qwen
./agent backend switch private/model-profiles/chosen.json --wait-idle 30
```

Create `chosen.json` from status's `profile` object. Its six required fields are
`LLM_MODEL`, `LLM_THINKING`, `LLM_REASONING`, `LLM_COMPAT_JSON`,
`LLM_CONTEXT_WINDOW` and `LLM_MAX_TOKENS`. Review the new model's compatibility
and limits; no keys or endpoints belong in this file. Compatibility accepts an
object or serialized JSON. Store profiles privately with mode 0600. Bilbo's current
Qwen profile is saved locally at `private/model-profiles/qwen-chat.json`.

A credential-free example is maintained in
[`deploy/model-profiles/qwen-chat.json`](../deploy/model-profiles/qwen-chat.json).
Its model ID uses the tested NVIDIA gateway's naming; check your own gateway's
catalog before use. Copy the example into `private/model-profiles/` when customizing
it, or pass the example directly to `./agent backend check` / `switch` on an
already configured installation. Credentials and gateway URLs remain in `.env`.

Selecting an unchanged profile performs no provider call or restart. For a change,
the helper checks existing Compose/image drift and makes one bounded synthetic
text request to the current gateway. It validates the proposed Compose delta,
backs up affected files and the previous profile, then holds the ordinary-turn
and specialist locks through agent recreation. It never interrupts active work.
The default wait is 30 seconds, configurable from 0 to 300. An idle native chat
also holds the lock: exit that chat before trying again after a busy refusal.

Only the agent container is recreated, using its existing image with no build,
pull or dependency restart. The helper validates health, the active model profile,
the identity hash and retained session prefixes, and unchanged auxiliary container
IDs. It leaves CLI selection untouched. Use `./agent desk --no-start` to recover
an exited Develop shell. There is a brief unavailability window and new turns can
receive HTTP 409 while the guard is held. This is not zero-downtime switching.

Changes persist in the managed `private/compose.backend.json`, appended last to
`.env`'s `COMPOSE_FILE`. Existing gateway credentials, memory/reflection models,
specialist settings, mounts and security settings are retained. Run from the
selected checkout's `.env`, without shell Compose overrides. Do not combine a
model switch with a pending image, port, volume or security configuration change.

`./agent backend check PROFILE` provides a standalone route check when needed;
`switch` already performs this for changed profiles. A completed text response is
not proof of tool behavior. Use isolated fresh and resumed sessions to qualify a
new model, and inspect the actual model recorded in messages. Avoid changing the
human's CLI selection or posting synthetic tests into their conversation.

Receipts and mode-0600 backups live under `private/backend-switches/RUN/`. For a
healthy installation, use the same switch command with its `previous-profile.json`
to revert. An error after configuration writes is marked `needs_review`; inspect
the actual state before recovering. The helper does not retry or automatically
roll back an uncertain operation. For an unhealthy deployment, review `env.before`
and the optional previous managed override, preserve intervening edits, confirm
no work is active, and restore only this switch's configuration before a targeted
recreation. Never delete volumes or stop the whole stack for a model switch.

## Manual configuration and gateway changes

Keep credentials in private configuration. Check the gateway's model catalog and
make a small compatibility request before changing an installation. A model name
alone does not establish support for tools, streaming or a particular thinking flag.

To change only the conversational agent, override `LLM_MODEL`, `LLM_THINKING` and
the model-specific `LLM_COMPAT_JSON` under `services.agent.environment` in the
installation's private Compose override. The common `.env` model can remain in use
by memory projections and reflection. Preserve existing compatibility fields and
the exact Compose file order. Codex, Claude and Perplexity use their separate settings.

Back up the override, confirm the turn lock is idle, validate `docker compose
config -q`, and apply `docker compose up -d --no-deps --wait agent`. Container
recreation retains mounted identity and sessions. Verify the actual model recorded
in both a fresh session and a resumed one, perform one observable tool call, and
compare identity hashes. Reattach or recover an exited developer shell afterward.

## Local conversational trial, 2026-10-17

The owner requested a more conversational backend. `agent-lab` now uses
`nvidia/qwen/qwen3.5-122b-a10b`, with `LLM_THINKING=off` and
`chatTemplateKwargs.enable_thinking=false`. The choice follows the available
gateway catalog and a live smoke test; it is not a claim of universal superiority.
Qwen documents this non-thinking mode in its
[model card](https://huggingface.co/Qwen/Qwen3.5-122B-A10B).

The fresh identity/chat turn completed in 2.016 seconds (`turn-sopshibq`). A saved
Nemotron-era session resumed on Qwen, called `read`, and correctly reported a
synthetic fixture's values in 2.725 seconds (`turn-nbnxr6kr`). These are single
observations, not latency benchmarks or full behavioral qualification. The identity
hash was unchanged; all five other service containers retained their IDs. The
workbench now selects a fresh `bilbo-qwen` conversation; old conversations remain.

Private backups and receipts are under `private/backend-switch-20261017/`.
The earlier specialist and memory qualification runs used the previous primary
model. Their results do not establish Qwen's end-to-end reliability with those tools.

A subsequent bounded Qwen check passed identity (2.8 s), actual journal recall
(6.1 s), and honest absence reporting for an empty memory project (3.7 s). A
knowledge draft was saved and retrieved in 28.0 s without memory writes, but the
agent corrected a missing-file error and continued despite a stop-on-failure
instruction. That workflow is a partial pass. Recall also repeated an inaccurate
explanation inherited from the stored record; retrieval does not validate memory
quality. These historical comparisons include prompt/tool changes, so they do not
establish superiority over tuned Nemotron. Delegated providers were not rerun.
