## Context

See proposal.md for why.

## Goals / Non-Goals

**Goals:**
- Close L3, L4, L7 and L8 with the smallest change each.

**Non-Goals:**
- Giving the lock back while chunked mode waits for space. The audit only suggests it. It would need a new sync and a new plan each time the lock is taken again, and a wait already ends when another run takes the lock over.

## Decisions

1. **Schema names (L4).** `_own_columns()` reads the names once from an empty in-memory catalog made by the migrations, so there is no second list to keep in step. Order in the file does not matter, only the set of names: older files went through the same migrations.
2. **Lost lock (L8).** `carry_out` and `carry_out_in_chunks` already take a `stop` function, so the callers pass `held.lost`. The file being uploaded is finished first: its key is content-checked and never overwritten, so finishing it is safe. The run ends as a stopped run (manifest written, no snapshot, as the catalog-sync spec says) with exit code 1.
3. **No window (L7).** `subprocess.CREATE_NO_WINDOW` on Windows, 0 elsewhere, in one constant.

## Risks / Trade-offs

- [L7 is not checked on a real Windows PC] → the flag is the documented one, and CI runs the tests on Windows.
