# Proposal

## Why

The maintainer wants the notice on the About page without "as far as the law allows", and wants it to say openly how IceDepot is tested: by hand mainly on a Mac (2026-12-25).

## What Changes

- The second point reads: "IceDepot comes as is, under the Apache 2.0 license. We are not responsible if something goes wrong. That includes lost or damaged files, a wrong click, and costs on your AWS bill."
- The first point drops the same words.
- "Tested as well as we can" becomes: "IceDepot is made with care, and we do our best to test it with the time and equipment we have. We try it by hand mainly on a Mac. On Windows and Linux we rely on automated tests, so some problems may slip through. Please try it with a few files first."

## Decisions

- The limit itself ("unless required by applicable law") stays where it counts, in sections 7 and 8 of the license. The page still names them, links to the license and says that the license is what counts. `LICENSE` is not changed.

## Impact

- `about.html` and its test.
