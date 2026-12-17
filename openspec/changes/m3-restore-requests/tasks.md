# Tasks

## 1. Estimate

- [x] 1.1 Restore rates for every region in `prices.json` (AWS Price List, 2026-12-17)
- [x] 1.2 `cost.restore_estimate` with tiers, days, free allowance and ready-within hours

## 2. Core

- [x] 2.1 `core/restore.py`: `restores.sqlite`, open basket per bucket, add by key, ids, folder, month, search; remove, clear; 1,000-file limit
- [x] 2.2 Request: basket file under `_restores/` with `If-None-Match`, `RestoreObject` a few at a time, answers recorded, resume
- [x] 2.3 Status: `Restore` header parsed, states, summary, ready-by and expiry

## 3. Command line and web

- [x] 3.1 `icedepot restore add|remove|clear|show|request|status|list`
- [x] 3.2 Restore page, basket page, add forms on gallery, folder and timeline pages
- [x] 3.3 docs/SPEC.md: restores in their own file, basket limit; README and CHANGELOG

## 4. Checks

- [x] 4.1 `uv run poe check` and `openspec validate --all --strict`
