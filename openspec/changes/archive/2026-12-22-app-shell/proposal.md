## Why

The web pages work, but each is a plain column of text with its own links, so it is hard to see where you are, what is going on and what to do next. The maintainer agreed a redesign in six steps (2026-12-22). This first step gives every page the same frame, colors, type and controls; the next steps change one part of the app each.

## What Changes

- Every page gets a sidebar with Overview, Library, Folders, Archive, Restore and Health, the run under way, the restore count and a line on the archive's health. On a phone the four main places are tabs at the bottom.
- One style sheet with design tokens for light and dark: the glacier palette, where coral means ready, green means verified or safe, and red means delete, and nothing else.
- Vendored fonts (Instrument Sans and JetBrains Mono, both under the OFL) and a small set of vendored icons (Lucide, ISC).
- Each page has one title that says what the page is. The app's name is in the sidebar.
- A browser tab without the session gets a readable page that says how to open IceDepot, instead of plain text. An address that does not exist gets a page inside the frame.
- The browser may keep the vendored files (style sheet, fonts, icons), checking each time that they are current. Pages are still never stored.
- `docs/SPEC.md` records the decisions of the redesign.

## Capabilities

### New Capabilities

- `web-design`: the frame, colors, type, controls and dates that every page of the web interface shares.

### Modified Capabilities

- `local-web-server`: the page for a tab without the session, and how long vendored files may be kept.

## Impact

- `web/static/` (style sheet, fonts, icon sprite, favicon), `web/templates/`, new `web/shell.py` and `web/human.py`, `web/app.py`, `web/security.py`, tests, NOTICE, `docs/SPEC.md`, CHANGELOG. No new Python dependency, no AWS call that was not made before.
