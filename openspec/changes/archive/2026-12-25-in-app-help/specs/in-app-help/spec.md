# in-app-help Specification

## Purpose

Explains each page in place to somebody new to it, in a few words, leads to the guide for more, and keeps every warning where the user decides.

## ADDED Requirements

### Requirement: Help on every page
Every page of the computer SHALL have a Help button, in the same place on each: below the menu on a wide screen, at the top on a narrow one. It SHALL open a panel over the page with what the page is for, a picture of three parts, three steps, what is easily misunderstood, and a link to the part of the guide on GitHub that says more. The page SHALL stay as it was. The help SHALL be short, about 90 words at most.

#### Scenario: Stuck on the archive page
- **WHEN** the user presses Help on the archive page
- **THEN** a panel says in three steps how to archive a folder, and what was typed in the form is still there after closing it

#### Scenario: Page without its own help
- **WHEN** the user presses Help on a page that has none of its own, such as About
- **THEN** the panel says how IceDepot works

### Requirement: Help for everyone
The help and the explained words SHALL open and close with the mouse, a finger and the keyboard, Escape included, and also without JavaScript. The panel SHALL have a name for screen readers, and closing it SHALL bring the focus back to the button. Everything in it SHALL be part of the page: no request SHALL leave the computer before the user presses a link to the guide.

#### Scenario: Keyboard only
- **WHEN** the user presses Enter on the Help button, then Escape
- **THEN** the panel opens with the focus on its Close button, then closes with the focus on the Help button

#### Scenario: Without JavaScript
- **WHEN** JavaScript is off and the user presses Help
- **THEN** the panel opens

### Requirement: Way to the guide
The menu SHALL link to the guide on GitHub, next to the About page, and the About page SHALL link to it too, for screens without that menu. Each link to the guide SHALL open in a new tab and lead to a heading that exists.

#### Scenario: A heading of the guide is renamed
- **WHEN** a heading that the help links to gets another name
- **THEN** a test fails until the link follows

### Requirement: First steps
Until all are done, the overview SHALL show four first steps: connect to Amazon, archive a small folder, look at it in Folders, see how to get files back. It SHALL tick off each one by itself, count them, and give one button for the next. A step SHALL count as done from what is true: signed in with a bucket, files in the archive, and the page opened while the archive has files. The user SHALL be able to hide the list for good in this browser.

#### Scenario: First start
- **WHEN** nothing is set up yet
- **THEN** the overview says "0 of 4 done", with one button that leads to the setup page

#### Scenario: After the first folder
- **WHEN** the first folder was archived
- **THEN** two steps are ticked, and the button leads to Folders

#### Scenario: All done
- **WHEN** the user has opened Folders and Restore with files in the archive
- **THEN** the list is gone from the overview

#### Scenario: Hidden
- **WHEN** the user presses "Hide this list" with nothing archived
- **THEN** the list does not come back, and the overview says that nothing is archived yet, with a button that leads to the archive page

### Requirement: Difficult words explained in place
Where a page cannot do without a difficult word (Deep Archive, bucket, catalog, audit, MFA, copies, safe to delete, Bulk, Standard), a small question mark next to it SHALL open one or two sentences that explain it, once on a page for each word.

#### Scenario: What is a bucket
- **WHEN** the user presses the question mark next to "Bucket" on the Health page
- **THEN** a small box says that it is their own storage space at Amazon

### Requirement: Warnings stay where the person decides
What protects the user's files or money (what is safe to delete, that a delete cannot be undone, prices, who can open a shared link, a free plan that ends) SHALL be on the page where the person decides, and not only in the help or in an explained word.

#### Scenario: Deleting
- **WHEN** the user opens the page that deletes a file from the archive, without opening the help
- **THEN** it says that this cannot be undone
