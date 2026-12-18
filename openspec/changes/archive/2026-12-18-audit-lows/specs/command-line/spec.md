## ADDED Requirements

### Requirement: Names shown safely in the terminal
File names, keys and paths that come from the catalog or the restore file SHALL be printed with control characters shown as escapes (for example `\x1b`), in search results, folder and timeline listings, restore lists, download results and share links, because the catalog can hold names from other computers.

#### Scenario: Escape character in a file name
- **WHEN** the catalog holds a file named `samui<ESC>[2Jx.jpg` and the user searches for `samui`
- **THEN** the result line shows `samui\x1b[2Jx.jpg` and no escape character reaches the terminal
