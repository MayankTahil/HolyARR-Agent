# Upgrading HolyArrs

This stack pins HolyArrs to a specific version in `compose.yaml`. Do not
change the pin without following this process.

## When to re-baseline

Re-baseline when any of the following changes in a new HolyArrs release:

| Trigger | Why |
|---|---|
| MCP tool set changes | `media_check.py` verifies the seven built-in tools are present (extra `plugin.*` tools only warn); a rename or removal will fail the check |
| API key scope vocabulary changes | The agent's REST key holds the coarse scopes `read,write` (see `.env.example`); a rename or removal means REST calls get 403 |
| Plugin permission vocabulary changes | `plugin/holyarrs-plugin.json` declares `access.actions` and `access.events` from HolyArrs' scope/event lists; a rename means the plugin is refused or silently told nothing |
| `min_app_version` in `plugin/holyarrs-plugin.json` requires a bump | The plugin will refuse to load |
| A REST endpoint used in `pi/extensions/media.ts`, `scripts/media_setup.py` or `scripts/media_check.py` changes shape | Tools and the wizard will return errors |
| The plugin hook protocol changes (stdin event lines, the Home widget `Card` shape, the plugin environment variables) | The bridge in `plugin/` speaks that protocol directly |

Patch releases (1.3.x → 1.3.y) are safe to take without re-baselining
unless the CHANGELOG lists an API change. Minor releases (1.3 → 1.4) always
require a re-baseline review.

## How to re-baseline

1. Read the CHANGELOG from the pinned version to the target:
   `gh api "repos/HolyArrs/HolyArrs/contents/CHANGELOG.md" --jq '.content' | base64 -d`
2. Run `./agent media-check` against a stack with the new version.
3. Fix any [FAIL] lines before committing the version bump.
4. Update `holyarrs: image: holyarrs/holyarrs:<new-version>` in `compose.yaml`.
5. Update `"min_app_version"` in `plugin/holyarrs-plugin.json` if the plugin
   uses any feature added in the new version, then rebuild and re-stage the
   plugin (`docker compose --profile install-plugin run --rm plugin-install`)
   and reload it from HolyArrs' developer folder.
6. Commit as: `Re-baseline on HolyArrs <version>: <one-line reason>`

## Drift detection

```sh
# Check if the running HolyArrs version has moved ahead of the pin:
./agent media-check
# The version check warns when the running version is more than a minor
# version ahead of the pin (when HolyArrs exposes its version on /health).
```
