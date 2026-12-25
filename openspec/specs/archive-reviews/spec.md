# archive-reviews Specification

## Purpose

Defines the list of folders under review on the archive page: how folders are added, read side by side in the background and saved on this computer, and how the ones the user agreed to are checked again and uploaded one after the other.

## Requirements

### Requirement: Add folders to the list
The archive page SHALL add each submitted folder, or chosen files of a folder, to a list, at any time, also while others are reviewed or uploaded. IceDepot SHALL review the folders of the list in the background, up to 4 side by side, in the order they were added; the others SHALL wait for their turn. The same folder with the same choices SHALL NOT be listed twice: it SHALL be looked at again.

#### Scenario: Three folders
- **WHEN** the user adds three folders one after the other
- **THEN** the page lists the three at once, all being read, and each shows its result when its own review ends

#### Scenario: Added during an upload
- **WHEN** the user adds a folder while another one is uploaded
- **THEN** the upload goes on and the new folder is read meanwhile

#### Scenario: Big and small folder
- **WHEN** the user adds a folder with 26,000 files and then one with 50
- **THEN** both are read at once, and the small one can be answered and uploaded while the big one is still read

#### Scenario: Fifth folder
- **WHEN** four folders are being read and the user adds another one
- **THEN** it waits, says so, and is read as soon as one of the four is done

### Requirement: The list
The list SHALL show for each folder its name, its path, its state in a word, how far it is, and once reviewed the files and size to upload and the storage price. A reviewed folder SHALL have a button that names the upload price and archives it. The list SHALL move without a click while something is under way, and SHALL keep what is typed in the form and the keyboard focus. Without JavaScript it SHALL have a link to refresh it instead.

#### Scenario: Typing while a folder is read
- **WHEN** the user types the path of the next folder while the list moves
- **THEN** the field keeps what was typed

### Requirement: Files that cannot be read are said
The list SHALL say how many files of a folder could not be read, and how many were chosen when the user chose files. It SHALL NOT call a folder reviewed, or offer to make a report, when none of its files could be read.

#### Scenario: Online-only files without a connection
- **WHEN** no file of a folder can be read
- **THEN** the list says "Not read" and offers to try again, not to make a report

### Requirement: The overview says what waits
The overview SHALL name what waits for the user: folders to answer for, uploads that wait since one was stopped or failed, and folders that were not read, not uploaded or not archived whole. Each SHALL link to where to go on.

#### Scenario: Sign-in ended with folders waiting
- **WHEN** the first of three uploads fails because the sign-in has ended
- **THEN** the overview says that the uploads wait and why, and links to the list

### Requirement: Nothing is uploaded without an answer
IceDepot SHALL upload a folder only after the user pressed its button on a page that showed its review. When the review is another one by then, IceDepot SHALL upload nothing and SHALL say so. The answer SHALL NOT be saved: after a restart the user is asked again.

#### Scenario: Old page
- **WHEN** a folder was reviewed again and the user presses the button of a page opened before
- **THEN** nothing is uploaded and the page leads to the new review

### Requirement: Uploads one after the other
IceDepot SHALL upload the folders agreed to one after the other, in the order of the answers, and SHALL never write to the bucket or the catalog for two of them, or for a sync or an audit beside them, at the same time. A review made during an upload SHALL leave out the catalog sync; reviews that end together SHALL sync one after the other. The user SHALL be able to take back a folder that waits for its turn.

#### Scenario: Two answers
- **WHEN** the user presses the button of two folders
- **THEN** the second waits, says so, and is uploaded when the first is done

#### Scenario: Review during a long sync
- **WHEN** a review is made while a sync writes a big catalog for longer than a few seconds
- **THEN** the review waits for the catalog, up to about two minutes, instead of failing

### Requirement: The computer stays awake for the whole list
IceDepot SHALL keep the computer awake from the first folder it reads to the last one of the list, and from the first upload to the last one agreed to, also during the checks between two folders.

#### Scenario: Three uploads overnight
- **WHEN** the user agreed to three uploads and leaves the computer alone
- **THEN** it does not go to sleep on its own before the third one ended

### Requirement: Uploads wait after a stop or a failure
When an upload is stopped or fails and others wait, they SHALL wait until the user presses "Go on with the others", or tries the failed one again, which SHALL then come first. The page SHALL say which upload they wait for. A folder that changed since its review, or cannot be read any more, SHALL NOT hold the others.

#### Scenario: Not signed in
- **WHEN** two folders were agreed to and the first upload fails because the sign-in has ended
- **THEN** the second one waits, and nothing is tried without the user

#### Scenario: Lock left behind
- **WHEN** the first of three uploads could not give its lock back and the second is refused because of it
- **THEN** the third waits, and the page of the second links to the unlock page

### Requirement: When a file counts as unchanged
IceDepot SHALL use the saved hash of a file only while its size, its modified time and, except on Windows, the time of its last change are the same. For a file that is online-only by now the last one SHALL NOT be compared, so it is not downloaded for the comparison.

#### Scenario: Other content, same date
- **WHEN** a program changed the content of a file and put its modified time back
- **THEN** the file is read again, and nothing is uploaded or called safe to delete from its old hash

### Requirement: Files that were not archived are said
A folder with files that were not archived, because the upload failed or because they could not be read, SHALL NOT be shown as archived. The list SHALL say how many files were left out, offer to try the folder again, and keep it over a restart. When files failed and none went up, the uploads that wait SHALL wait as after a failure.

#### Scenario: No file went up
- **WHEN** the connection is lost and every file of a folder fails
- **THEN** the list says "Not archived" with the number of files and "Try again", and the next upload waits

### Requirement: Check before the upload
Just before it uploads a folder, IceDepot SHALL list its files again, read those that changed, and plan again. When a file was changed, added or removed since the review, more would be uploaded than the user agreed to, or the archive is in another region than the one whose prices were shown, IceDepot SHALL upload nothing, show the new review with what changed, and wait for a new answer.

#### Scenario: New photo in the folder
- **WHEN** a photo was added to the folder between the review and the upload
- **THEN** nothing is uploaded, and the page says that 1 file was changed, added or removed and shows the new numbers

#### Scenario: No room for the downloads
- **WHEN** the disk has no room for the online-only files the upload has to download
- **THEN** nothing is uploaded and the page says how much space is needed

#### Scenario: Nothing changed
- **WHEN** no file changed since the review
- **THEN** no file is read again and the upload starts

#### Scenario: Other region
- **WHEN** a folder was reviewed before the sign-in at the prices of one region, and the user signs in to an archive in another one and presses the upload button
- **THEN** nothing is uploaded, and the page names both regions and shows the new price

#### Scenario: The rules changed
- **WHEN** the user changes what to leave out in Settings after the review, and files of the folder are left out or taken in because of it
- **THEN** nothing is uploaded, and the new review says that what to leave out was changed

#### Scenario: Rules that change nothing in the folder
- **WHEN** a rule that matches no file of the folder is added, and one new file appears in it
- **THEN** the new review says that 1 file was changed, added or removed, and does not name the rules

### Requirement: The list is saved on this computer
IceDepot SHALL save the folders of the list, and the hash of each file as it is read, in a file of its own in the app data folder, `reviews.sqlite`. When it starts it SHALL bring the list back and review each folder, without reading again a file that did not change. A folder that was archived whole SHALL be forgotten.

#### Scenario: Restart after a review
- **WHEN** IceDepot is stopped after a folder was reviewed, and started again
- **THEN** the folder is in the list with its review, and none of its files was read again

#### Scenario: Restart during a review
- **WHEN** IceDepot is stopped after half of the files of a folder were read, and started again
- **THEN** the review goes on, and reads the other half only

### Requirement: Stopped folders stay stopped
A folder the user stopped SHALL come back as stopped after a restart, and be read again only when the user asks.

#### Scenario: Stopped by the user
- **WHEN** the user stops the review of a folder, and IceDepot is started again
- **THEN** the folder is in the list as stopped, and none of its files is read or downloaded

### Requirement: Problems with the saved list
When something cannot be read from the saved list or saved in it, IceDepot SHALL say so, keep the other folders and work without it. What could not be saved SHALL be tried again with the next files.

#### Scenario: One folder makes no sense
- **WHEN** a saved folder has settings this IceDepot does not know
- **THEN** it leaves the list with a message that names it, and the others stay

### Requirement: The list never leaves this computer
The saved list SHALL NOT be sent to the bucket. A catalog sync, a downloaded catalog snapshot and a catalog rebuild SHALL NOT add, change or remove a folder of the list.

#### Scenario: Sync with another computer
- **WHEN** this computer takes over the catalog saved by another one
- **THEN** its list is what it was before

### Requirement: Remove from the list
"Remove" SHALL take a folder off the list and forget its review, also while it is read, and SHALL NOT touch any local file or anything in the archive. A folder that is being uploaded SHALL NOT be removed: the page SHALL say to stop the upload first.

#### Scenario: Remove a reviewed folder
- **WHEN** the user presses Remove on a folder
- **THEN** it leaves the list, its files are where they were, and nothing in the bucket changed

### Requirement: The list does not call files safe
The list SHALL say when the upload of a folder finished and lead to its page for what is safe to delete. It SHALL NOT itself say how many files are, nor that the folder is archived now: files can have been deleted from the archive since.

#### Scenario: Archived last night
- **WHEN** a folder was archived hours ago
- **THEN** its row says "Finished", when, and to open it to see what is safe to delete here

### Requirement: Folders at work share the free space
Several folders may be read while another is uploaded. The free space check of one SHALL leave out what the others still have to download to the same disk. When several are read, the first of the list SHALL get the room, unless it has not asked for it within a minute. When the others are why there is no room, the page SHALL say so, and to free up space.

#### Scenario: Room for one
- **WHEN** an upload still has to download 2 GB, the disk has 2.5 GB free, and a folder with online-only files is reviewed
- **THEN** no file of that folder is read, and the page says that other folders at work still need 2 GB

#### Scenario: Two at the same moment
- **WHEN** two folders start together, as after a restart, and the disk has room for the online-only files of one
- **THEN** the first of the list is read, also when it takes longer to list its files, and the other says why it is not

### Requirement: Folders share the downloads
The folders at work SHALL share the 8 downloads at a time that one folder may have when online-only files are read, in equal parts. When another folder starts, the downloads under way SHALL end first, so there can be more than 8 for a short while. A folder SHALL use more again when others are done.

#### Scenario: Two online-only folders
- **WHEN** two folders with online-only files are read at once
- **THEN** each downloads 4 files at a time, and the second one 8 when the first is done

### Requirement: Files left out by the rules are said in the list
A folder of the list SHALL say how many of its files the user's rules leave out, when there are any, both after its review and after its upload. A folder whose files are all left out SHALL NOT be called archived.

#### Scenario: Most files left out
- **WHEN** 5 of the 6 files of a folder are left out
- **THEN** its row says "1 file to upload" and "5 files left out by your rules"
