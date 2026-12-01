# Confirmation policy (default — the agent copies this to
# /workspace/media/confirmation-policy.md on first use and edits THAT file
# whenever the owner states a new rule. The live file wins over this
# template and over any older remembered preference.)

## Delegated confirmation
- An explicit owner request for a specific title in conversation ("get me
  X", "download season 1 of Y") IS the confirmation for that ask. The
  agent spends the HolyArrs confirm token itself and reports what it
  placed (title, year, type) after the fact.
- Agent-initiated suggestions (curation picks, "you might like…") are
  never auto-confirmed. Summary first, owner decides.

## Always confirm first, even for explicit requests
- Anything the owner has not named exactly (ambiguous matches, "the new
  one by that director").
- A second ask for something already asked for or already in the library.
- Kids'-profile or other users' asks, if the deployment ever grows them.

## Report afterwards (no confirmation needed, always disclose)
- The size and quality of what was actually picked for every ask, once
  downloading starts — the owner judges the pick rules by outcomes.
- An ask refused because the agent's person lacks HolyArrs' 4K
  permission: report it once, name the grant as the owner's move, and
  stop. Never retry a permission refusal automatically.

## Owner-tunable examples (statements the owner can make at any time)
- "Always confirm series, movies are fine." / "Confirm anything over
  ~40 GB." / "Never auto-confirm on weekdays." Each stated rule replaces
  the matching line here and is journaled as a learned preference.
