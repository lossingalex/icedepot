# Tasks

## 1. Core

- [x] 1.1 `share`: what can be shared, restore header reading, link session with a one-object session policy, end time, presigned URL with the download name
- [x] 1.2 Setup template: `IceDepotUser` `MaxSessionDuration` 43200

## 2. Command line and web

- [x] 2.1 `icedepot share KEY [--hours N] [--preview]`
- [x] 2.2 `/share` page and form, fixed error texts, Share button in the lightbox

## 3. Tests and docs

- [x] 3.1 Core tests with moto (restored, not restored, still restoring, preview, one-hour role, restored copy ending first, names, session policy)
- [x] 3.2 CLI and web page tests
- [x] 3.3 Template test for the session lengths
- [x] 3.4 `docs/SPEC.md` 4.4 and the README
