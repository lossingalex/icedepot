## ADDED Requirements

### Requirement: A page that gets no answer says so
A page that refreshes itself SHALL say at its top when IceDepot does not answer any more, and what to do, and SHALL take that away at the next good answer. A page from before IceDepot was started again SHALL say that it is an old one.

#### Scenario: IceDepot was closed
- **WHEN** an upload is shown and the terminal window with IceDepot is closed
- **THEN** within a few seconds the page says that IceDepot does not answer any more and that the page no longer changes

#### Scenario: Started again
- **WHEN** IceDepot is started again and an old tab asks it for news
- **THEN** the tab says that it is from before, and to open the page from the new link

### Requirement: Links can be read on tinted ground
The text of links SHALL have a contrast of at least 4.5 to 1 on every ground they stand on, in light and in dark.

#### Scenario: Filters of the library
- **WHEN** the library is filtered in the light version
- **THEN** the link Clear has a contrast of at least 4.5 to 1
