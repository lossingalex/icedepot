## MODIFIED Requirements

### Requirement: Home page sync
When the overview or the health page finds the sign-in ready, IceDepot SHALL start one sync per server run in the background and both pages SHALL show one line on the catalog: syncing, up to date, downloaded (from which computer, and when it was saved, in local time and in words), uploaded, merged, left for later (and why), or the error. The health page SHALL offer a "Sync now" button that starts another sync.

#### Scenario: Page after start
- **WHEN** the user opens the overview while signed in, and the sync has downloaded the other computer's catalog
- **THEN** the page says the catalog saved by that computer was downloaded

#### Scenario: The next day
- **WHEN** a catalog saved today at 21:35 was downloaded, and the user opens the overview again the next day without a new sync
- **THEN** the page says it was saved yesterday, 21:35
