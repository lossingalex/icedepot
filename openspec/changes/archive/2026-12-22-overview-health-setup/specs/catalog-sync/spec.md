## MODIFIED Requirements

### Requirement: Home page sync
When the overview or the health page finds the sign-in ready, IceDepot SHALL start one sync per server run in the background and both pages SHALL show one line on the catalog: syncing, up to date, downloaded (from which computer), uploaded, merged, left for later (and why), or the error. The health page SHALL offer a "Sync now" button that starts another sync.

#### Scenario: Page after start
- **WHEN** the user opens the overview while signed in, and the sync has downloaded the other computer's catalog
- **THEN** the page says the catalog saved by that computer was downloaded

### Requirement: Home page follows a running sync
While a sync runs, the overview and the health page SHALL load again by themselves when it has ended: with JavaScript they ask the local server every few seconds, without it they reload every few seconds. They SHALL stop once the sync has ended.

#### Scenario: Sync ends
- **WHEN** the home page is open while a sync runs, and the sync ends
- **THEN** the page shows the result of the sync without the user reloading it, and no longer reloads itself

