## ADDED Requirements

### Requirement: The list at the top of a folder's page
When the list holds more than one folder, the page of a folder SHALL show at its top how many folders the list has and how many are in each state, and up to four folders, this one and those next to it in the list, each with its name, its state in a word and, while it is read or uploaded, how far it is in percent. Each SHALL link to its page, and the current one SHALL be marked for screen readers too.

#### Scenario: Two folders read at once
- **WHEN** `2016` and `2017` are read and the user opens the page of `2016`
- **THEN** the top says "2 folders, all reading", shows both with their percent, and `2017` opens with one click

#### Scenario: Long list
- **WHEN** the list has eight folders and the user opens the sixth
- **THEN** the top counts all eight by state and shows four of them, the sixth among them

#### Scenario: Only one folder
- **WHEN** the list has one folder
- **THEN** the top shows no list, only the way back and the button to add a folder

### Requirement: The list at the top moves
The list at the top of a folder's page SHALL move without a click while a folder of the list is under way, also when the folder of the page is not, and SHALL keep the keyboard focus.

#### Scenario: Reviewed folder while another one is read
- **WHEN** the user looks at the cost of a folder while another one is read
- **THEN** the state of the other one moves, and a speed limit being typed stays

## MODIFIED Requirements

### Requirement: Live progress
With JavaScript on, only the moving part of a run's page, the folders of the list at its top and the run shown in the frame SHALL be replaced, every 2 seconds, and the whole page SHALL load again when the run reaches another step or ends. With JavaScript off, the page SHALL reload itself every 2 seconds while the run lasts. The script SHALL be served by IceDepot and SHALL be loaded only while a run, or another folder of the list, is under way.

#### Scenario: Typing during an upload
- **WHEN** the user types a speed limit while the progress moves
- **THEN** the field keeps what was typed

#### Scenario: Upload ends
- **WHEN** the upload ends while its page is open
- **THEN** the page shows the Clean up step without a click

#### Scenario: JavaScript off
- **WHEN** the browser has JavaScript disabled
- **THEN** the page reloads itself until the run ends
