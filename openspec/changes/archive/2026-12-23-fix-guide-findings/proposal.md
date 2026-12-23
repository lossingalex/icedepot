# Proposal

## Why

While the user guide was written, every page was compared with it. Four things in the app were wrong or missing:

- The setup does not say that AWS closes a free plan account after 6 months at most and deletes its content 90 days later. An archive in such an account would be lost. Only the guide says it.
- The first page says "about $1 a month per terabyte". That is true in three of the six regions with known prices; it is about $2 in Frankfurt, Singapore and Sydney.
- Without the Apple Photos part, `icedepot photos` proposes a `uvx` line that needs PyPI, where IceDepot is not published. The line cannot work.
- The delete page shows the last sync as raw UTC text, seven hours off for a person seven hours ahead of UTC, while the pages should show local times in words.

## What Changes

- The setup page, above the steps, and `icedepot setup aws`, before the steps, warn about the free plan, say how to see whether an account is on it and what to do, and link to AWS's page about its plans.
- They also say which sign-up to use for a new account. AWS now has two, and the setup does not work in an account made with the newer, shorter one: AWS denies `iam:*LoginProfile*` there on every plan, and the setup stack creates the everyday user with a password. On its free plan AWS also refuses uploads to Deep Archive. "Sign up for AWS (advanced)" has no such limits and lets the person choose the plan.
- The first page says "about $1 to $2 a month per terabyte in most regions", and so do the README and the guide: a few regions without bundled prices cost more (São Paulo about $3). A test compares it with the bundled prices.
- The Photos message gives the install line of the guide, on a line of its own to copy. A test compares it with the guide.
- The delete page says "last matched the bucket ... today, 21:35".
- The same raw UTC text was in the line on the catalog sync ("saved by laptop on 2026-12-23T14:35:00Z") on the overview, the health page and the page of an archive, and in the terminal. The overview and the health page now use the same words as the delete page. The page of an archive and the terminal give the local date and time, as the restore commands do.
- The times of the archive lock were raw UTC too, in the terminal and in the message of an archive that finds the lock taken. They are local now.
- When the computer that saved a catalog is not known, the line says "Downloaded the catalog saved yesterday, 22:03", not "Downloaded the catalog yesterday, 22:03".

## Decisions

- The warning is shown to everyone, also when the setup is done: IceDepot cannot read the plan of an account. Its roles have no right to, and a new right would mean a stack update for everybody. The warning says that accounts created before 15 July 2025 are not concerned.
- It is not one of the numbered steps: it comes before them, and the step numbers stay as they are.
- A time in words is worked out each time the page is shown, so "today" does not stay when the day is over. Messages of an archive run are kept as text, so they hold a date and a time; `web-design` now says so.

## Facts checked

On 2026-12-23, on AWS's pages: [Choosing a plan](https://docs.aws.amazon.com/awsaccountbilling/latest/aboutv2/free-tier-plans.html), [Free Tier terms](https://aws.amazon.com/free/terms/) and [the announcement of the free plan](https://aws.amazon.com/blogs/aws/aws-free-tier-update-new-customers-can-get-started-and-explore-aws-with-up-to-200-in-credits/) (accounts created before 15 July 2025 stay on the older free tier, which closes no account), [the two ways to sign up](https://docs.aws.amazon.com/accounts/latest/reference/sign-up-for-aws.html) and [what AWS denies in accounts of the newer one](https://docs.aws.amazon.com/accounts/latest/reference/scps-and-rcps-for-projects.html). Read in the documentation, not tried with a real account.

## Impact

- `setup_guide.py`, `setup.html`, `_first_start.html`, `integrations/apple_photos.py`, `core/sync.py`, `core/marker.py`, `web/human.py`, `web/delete.py`, `web/catalog_sync.py`, `cli/main.py`, the guide and the changelog. No new dependency, no AWS call, no change to the setup template.
