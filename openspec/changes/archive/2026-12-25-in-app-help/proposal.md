# Proposal

## Why

The maintainer finds the explanations of the app heavy, "How moving works" on the Folders page first, and asked to make the whole app easier for a new user: shorter texts, help where it is needed, and a way to the guide (2026-12-25).

## What Changes

- **Less text on the pages.** "How moving works" becomes one line. The archive page, the reviews, Settings, the setup page and the overview say what they said in fewer words. The preview choices are closed under a line that says what is chosen.
- **A Help button on every page**, always in the same place. It opens a panel at the side with a small picture, three steps, and a link to the matching part of the guide.
- **Getting started**, a list of four steps on the overview, which ticks itself off and can be hidden.
- **A small question mark** next to the few difficult words a page cannot do without.
- **A link to the guide** in the menu, next to About, and on the About page.
- Empty pages say what to do next, with one button.

## Decisions

- **Warnings stay on the pages.** What is safe to delete, prices, that a delete cannot be undone, the free plan of AWS: each is read where the person decides. The help repeats, it does not replace.
- **The help is a part of the page, opened by the browser itself** (`popover`), so it works without JavaScript, with the keyboard and within the content policy, and nothing is loaded. A browser from before 2024 without `popover` shows the help at the end of the page instead of the button.
- **No tour that opens by itself.** People close such tours without reading, and they come back to a question later, on the page where they have it.
- **The picture is made of the app's own icons**, not screenshots: it follows light and dark, stays sharp, and does not go out of date when a page changes.
- **The guide stays on GitHub**, the only text to keep up to date in one place. A test checks that each link leads to a heading that exists.
- **What was looked at is kept in a cookie**, like the other choices on how the pages look. Nothing new is stored in the settings or the archive.

## Impact

- New `web/guide.py`, `web/getting_started.py`, `templates/_help.html`; most page templates; `icedepot.css`; five more Lucide icons in `icons.svg`. No new dependency.
