## ADDED Requirements

### Requirement: Add folders to the list
The archive page SHALL add each submitted folder, or chosen files of a folder, to a list, at any time, also while others are reviewed or uploaded. IceDepot SHALL review the folders of the list in the background, one after the other, in the order they were added. The same folder with the same choices SHALL NOT be listed twice: it SHALL be looked at again.

#### Scenario: Three folders
- **WHEN** the user adds three folders one after the other
- **THEN** the page lists the three at once, the first being read and the others waiting, and each shows its result when its review ends

#### Scenario: Added during an upload
- **WHEN** the user adds a folder while another one is uploaded
- **THEN** the upload goes on and the new folder is read meanwhile

### Requirement: The list
The list SHALL show for each folder its name, its path, its state in a word, how far it is, and once reviewed the files and size to upload and the storage price. A reviewed folder SHALL have a button that names the upload price and archives it. The list SHALL move without a click while something is under way, and SHALL keep what is typed in the form and the keyboard focus. Without JavaScript it SHALL have a link to refresh it instead.

#### Scenario: Typing while a folder is read
- **WHEN** the user types the path of the next folder while the list moves
- **THEN** the field keeps what was typed

### Requirement: Nothing is uploaded without an answer
IceDepot SHALL upload a folder only after the user pressed its button on a page that showed its review. When the review is another one by then, IceDepot SHALL upload nothing and SHALL say so. The answer SHALL NOT be saved: after a restart the user is asked again.

#### Scenario: Old page
- **WHEN** a folder was reviewed again and the user presses the button of a page opened before
- **THEN** nothing is uploaded and the page leads to the new review

### Requirement: Uploads one after the other
IceDepot SHALL upload the folders agreed to one after the other, in the order of the answers, and SHALL never write to the bucket or the catalog for two of them, or for a sync or an audit beside them, at the same time. A review made during an upload SHALL leave out the catalog sync. The user SHALL be able to take back a folder that waits for its turn.

#### Scenario: Two answers
- **WHEN** the user presses the button of two folders
- **THEN** the second waits, says so, and is uploaded when the first is done

### Requirement: Uploads wait after a stop or a failure
When an upload is stopped or fails and others wait, they SHALL wait until the user presses "Go on with the others", or tries the failed one again, which SHALL then come first. The page SHALL say which upload they wait for. A folder that changed since its review, or cannot be read any more, SHALL NOT hold the others.

#### Scenario: Not signed in
- **WHEN** two folders were agreed to and the first upload fails because the sign-in has ended
- **THEN** the second one waits, and nothing is tried without the user

#### Scenario: Lock left behind
- **WHEN** the first of three uploads could not give its lock back and the second is refused because of it
- **THEN** the third waits, and the page of the second links to the unlock page

### Requirement: Files that were not archived are said
A folder with files that were not archived, because the upload failed or because they could not be read, SHALL NOT be shown as archived. The list SHALL say how many files were left out, offer to try the folder again, and keep it over a restart. When files failed and none went up, the uploads that wait SHALL wait as after a failure.

#### Scenario: No file went up
- **WHEN** the connection is lost and every file of a folder fails
- **THEN** the list says "Not archived" with the number of files and "Try again", and the next upload waits

### Requirement: Check before the upload
Just before it uploads a folder, IceDepot SHALL list its files again, read those whose size or modified time changed, and plan again. When a file was changed, added or removed since the review, or more would be uploaded than the user agreed to, IceDepot SHALL upload nothing, show the new review with what changed, and wait for a new answer.

#### Scenario: New photo in the folder
- **WHEN** a photo was added to the folder between the review and the upload
- **THEN** nothing is uploaded, and the page says that 1 file was changed, added or removed and shows the new numbers

#### Scenario: Nothing changed
- **WHEN** every file has the size and modified time of the review
- **THEN** no file is read again and the upload starts

### Requirement: The list is saved on this computer
IceDepot SHALL save the folders of the list, and the hash of each file as it is read, in a file of its own in the app data folder, `reviews.sqlite`. When it starts it SHALL bring the list back and review each folder, without reading again a file whose size and modified time are the same. A folder that was archived whole SHALL be forgotten. When the file cannot be read or written, IceDepot SHALL say so and the page SHALL work without it.

#### Scenario: Restart after a review
- **WHEN** IceDepot is stopped after a folder was reviewed, and started again
- **THEN** the folder is in the list with its review, and none of its files was read again

#### Scenario: Restart during a review
- **WHEN** IceDepot is stopped after half of the files of a folder were read, and started again
- **THEN** the review goes on, and reads the other half only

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
