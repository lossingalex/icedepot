## ADDED Requirements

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
