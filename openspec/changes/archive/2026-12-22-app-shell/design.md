## Context

The pages are server-rendered Jinja templates under a self-only Content Security Policy, and work without JavaScript. Both stay.

## Decisions

- **One hand-written style sheet with custom properties.** No CSS framework and no build step. Dark mode follows the system setting by changing the tokens only.
- **Color has a fixed meaning.** Glacier blue is for actions and links, coral only for "ready to download", amber for restoring and warnings, green only for verified and safe, red only for deleting and problems. A state always has its word next to the color.
- **Fonts are vendored** as variable WOFF2 files for Latin and Latin Extended (Instrument Sans) and Latin (JetBrains Mono), about 80 KB in all. Names in other scripts fall back to the system's fonts.
- **Icons are one SVG sprite** used with `<use href="/static/icons.svg#name">`, which the policy allows. They only decorate, so they are hidden from screen readers and always have a text next to them.
- **The frame never waits for AWS.** The health line repeats the last check that a page made, and says so when there was none. The restore count comes from the local restore records and is read only when that file exists.
- **Dates** are shown in the computer's time zone, in words ("today, 21:35", "Sat 26 Dec"). The server runs on the person's own computer, so its zone is theirs. Capture dates are shown as the camera wrote them.
- **The page for a tab without the session** cannot load the style sheet, because that needs the session too. It carries one style block, allowed by its hash on that response alone, and nothing else is allowed on it (`default-src 'none'`). Programs that do not ask for HTML still get plain text.
- **Vendored files use `no-cache`**: with `no-store` the fonts were fetched again on each page and the text flashed. They hold nothing private.

## Risks

- The Library entry opens the present gallery, with the timeline as its second tab, until the next step merges them.
