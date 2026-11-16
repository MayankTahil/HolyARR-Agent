---
name: worklog-summary
description: Summarize a CSV work log by owner with exact decimal duration totals, row counts and a verifiable JSON artifact.
---

Input is UTF-8 CSV with `owner` and `seconds` columns. Extra columns are allowed.
Owner must be nonblank; seconds must be a finite nonnegative decimal. CSV blank
lines are ignored; malformed values are rejected. Inputs are bounded to 2 MB,
durations to 32 characters and decimal exponents to ±12. Do not guess durations or
silently omit data rows. Use the bundled script, which computes with Decimal:

```sh
python3 PATH_TO_THIS_SKILL/scripts/summarize.py INPUT.csv OUTPUT.json
```

Replace PATH_TO_THIS_SKILL with this advertised skill's directory. The script
creates a JSON artifact atomically with sorted owner totals and source hash.
Inspect the artifact and independently reconcile counts and totals with the input
before claiming verification. The script receipt establishes its execution only.
Publishing or delivering the artifact is a separate, explicitly authorized action.
