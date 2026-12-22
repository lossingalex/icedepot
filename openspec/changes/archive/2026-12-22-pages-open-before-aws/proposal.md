# Proposal

## Why

A click on Overview or Health seems to do nothing for several seconds: the page is sent only once AWS has answered 11 questions or more, one after the other. During an archive run the connection is busy, and it takes longer still.

## What Changes

- Overview and Health open at once with what this computer knows. Each part that needs AWS shows that it is being checked and fills in when its answer comes: first the sign-in, then the bucket, then the details of the sign-in. A part that fails or takes long says so, and the rest stays.
- Seven checks of the bucket, which do not depend on each other, are asked at the same time.
- An answer with a ready sign-in is shown again for a minute, so a page that loads again after a sync does not ask everything once more. **Check again** always asks.
- Without JavaScript, the page opens the same way, then loads itself once with everything.

## Capabilities

### Modified Capabilities

- `home-page`: opens before AWS answers.
- `bucket-health`: the health page fills in; checks at the same time.

## Impact

- New `web/look.py`; `core/status.py`, `core/health.py`, `web/overview.py`, `web/health.py` and their templates. No new dependency, no change to the setup template. One more read (MFA) when the overview is opened.
