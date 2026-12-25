# web-design Specification

## Purpose

Defines what all pages of the local web interface share: the frame around the content, the meaning of colors and state words, how dates are written, and the rules that keep every page usable with a keyboard, a screen reader, a phone or without JavaScript.

## Requirements

### Requirement: The same frame on every page
Every page SHALL show navigation to Overview, Library, Folders, Archive, Restore, Health and Settings, SHALL mark the place the page belongs to, and SHALL offer a link that skips to the content. On a screen up to 700 px wide, Library, Folders, Archive and Restore SHALL be tabs at the bottom, and Overview, Health and Settings SHALL be reachable from the top bar.

#### Scenario: Where am I
- **WHEN** the user opens the folder view
- **THEN** the page shows the seven places and marks Folders as the current one

#### Scenario: Share and delete
- **WHEN** the user opens the share or the delete page of a file
- **THEN** Library is marked, since those pages start from it

### Requirement: Run under way
While a page run reads or uploads files, every page SHALL show what it is doing and how many files are done, with a link to the run.

#### Scenario: Looking around during an upload
- **WHEN** an upload started on the archive page is under way and the user opens the library
- **THEN** the frame shows "Uploading" with the files done and to do, linked to the run page

### Requirement: Restore count
The Restore entry SHALL show how many restored files can be downloaded and were not yet, or, when there are none, how many files are in the restore basket. It SHALL come from the local restore records, without an AWS call.

#### Scenario: Files ready
- **WHEN** three restored files are ready and one of them was downloaded and verified
- **THEN** the Restore entry shows 2, ready to download

#### Scenario: Files in the basket
- **WHEN** no restored file is ready and the basket holds five files
- **THEN** the Restore entry shows 5, in the basket

### Requirement: Health line
The frame SHALL show the archive's health in a few words (healthy, needs a look, the number of problems, not signed in, AWS not reached) and when the catalog was last synced. It SHALL repeat the last check a page made and SHALL NOT make an AWS call itself; before the first check it SHALL say that nothing was checked yet.

#### Scenario: A page that does not reach AWS
- **WHEN** the user opens the folder view as the first page
- **THEN** no AWS call is made and the health line says it was not checked yet

#### Scenario: After the overview
- **WHEN** the overview found one problem and the user opens the folder view
- **THEN** the health line says there is 1 problem in the bucket

### Requirement: Colors and words of states
A file's state SHALL be named Archived, Restoring or Ready, always as a word next to any color. Green SHALL be used only for verified and safe to delete, coral only for ready to download, and red only for deleting and problems. Text SHALL have a contrast of at least 4.5 to 1 with its background, in light and in dark.

#### Scenario: Without color
- **WHEN** a person cannot tell the colors apart
- **THEN** every state and health line can still be read from its words

#### Scenario: Dark setting
- **WHEN** the system is set to dark
- **THEN** every page uses the dark colors, with the same meanings

### Requirement: Dates in words
Pages SHALL show dates and times in the time zone of the computer, in words such as "today, 21:35" or "Sat 26 Dec". A message kept from an archive run SHALL show them as a local date and time, such as "2026-12-23 21:35", because "today" would not stay true. A capture date SHALL be shown as the camera wrote it.

#### Scenario: Time zone
- **WHEN** something happened at 14:00 UTC today and the computer's zone is seven hours ahead
- **THEN** the page shows "today, 21:00"

#### Scenario: Message of an archive run
- **WHEN** an archive run finds the archive locked by another computer
- **THEN** its message gives since when and until when as local dates and times, not in UTC

### Requirement: Works for everyone
Every page SHALL work without JavaScript and hold no inline script or style, SHALL have one top heading that names the page, and SHALL be usable with a keyboard with a visible focus. Movement SHALL be off when the system asks for less motion.

#### Scenario: JavaScript off
- **WHEN** the browser has JavaScript disabled
- **THEN** every page and form of the app still works

#### Scenario: One title
- **WHEN** a screen reader lists the headings of a page
- **THEN** there is one first-level heading, which names the page

### Requirement: Vendored look
The style sheet, fonts and icons SHALL come with the app and SHALL be listed with their licenses in NOTICE.

#### Scenario: Offline
- **WHEN** the computer has no internet connection
- **THEN** the pages show their own fonts and icons

### Requirement: Unknown address
For an address the app does not have, the server SHALL answer 404 with a page inside the frame that leads back to the overview and the library.

#### Scenario: Old link
- **WHEN** a signed-in browser opens an address that does not exist
- **THEN** the page says so and offers the overview and the library

### Requirement: Lock sign
While another run holds the archive lock, the frame of every page SHALL show "Archive locked" and the name of its computer, linked to the unlock page. It SHALL NOT show the lock of this app's own work, nor an expired one. No page SHALL wait for it: it comes with the look at AWS of the overview and the health page, and a page opened a minute or more after the last read SHALL start a new read in the background, for the next page.

#### Scenario: Locked by another computer
- **WHEN** `laptop` holds the lock and the user opens the overview, then the library
- **THEN** both show "Archive locked by laptop", on the overview once AWS has answered

#### Scenario: This app is uploading
- **WHEN** an upload of this app is under way
- **THEN** no page says the archive is locked

### Requirement: The frame follows the uploads
The sign-in state and the lock sign in the frame SHALL follow every answer of AWS that a review or an upload gets.

#### Scenario: The sign-in ended
- **WHEN** an upload finds that the AWS sign-in ended
- **THEN** the menu of the next page says "Not signed in"

### Requirement: Head of a page inside another one
A page that shows one item of a place SHALL be able to start with a header over the whole width that holds a back button naming where it leads, the path to the page as links with the page itself last, the title, and the buttons of the page. A name too long for the path SHALL be shortened there and whole in the title.

#### Scenario: Back from a folder under review
- **WHEN** the user opens the page of a folder of the archive list
- **THEN** the header has "Back to your list", the path Archive and the folder's name, and the title

#### Scenario: Phone
- **WHEN** the screen is 390 px wide
- **THEN** the buttons are below the title and nothing is cut off

### Requirement: Big numbers can be read
Counts of files on the pages of a run, on the review and in the frame SHALL have a separator between thousands.

#### Scenario: Large folder
- **WHEN** 12407 of 26840 files are read
- **THEN** the page and the frame show "12,407 of 26,840 files"

### Requirement: One percent for a folder
How far a folder is SHALL be worked out by size, and be the same on its page, in the list and in the frame.

#### Scenario: Many small files first
- **WHEN** 46% of the files of a folder and 64% of their size are read
- **THEN** its page, the list and the frame all show 64% done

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
