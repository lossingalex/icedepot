## ADDED Requirements

### Requirement: Files that left the archive leave the basket
A file that this computer deletes from the archive SHALL leave the open basket at once. Files deleted on another computer SHALL leave it when the basket is opened or requested after a sync, and IceDepot SHALL say how many. A catalog that knows nothing of the bucket SHALL take nothing out.

#### Scenario: Deleted here
- **WHEN** a file in the basket is deleted from the archive on this computer
- **THEN** it is no longer in the basket

#### Scenario: Deleted on another computer
- **WHEN** a sync brings the delete of 2 files that are in the basket, and the user opens the Restore page
- **THEN** the page says that 2 files were taken out because they are not in the archive any more, and the price is for the others

### Requirement: A refused file does not hold back the email
When S3 will restore some files of a basket and the request of others failed, IceDepot SHALL write the marker for the failed ones too, or the email would wait for them for ever. Before such a file is requested again, its marker SHALL be removed. When S3 then starts to restore one, the `.sent` file of the basket SHALL be removed too, so an email comes for it. The basket file SHALL be written only once.

#### Scenario: One file fails
- **WHEN** S3 refuses the restore of one file of a three-file basket
- **THEN** that file's marker is written, and the email comes when the other two are restored

#### Scenario: Asked for again
- **WHEN** the user requests the refused file once more
- **THEN** its marker is removed first, so the email waits for it

#### Scenario: After the first email
- **WHEN** the email for the other files was sent, and S3 accepts the refused file at the second request
- **THEN** a second email comes when that file is ready

#### Scenario: Already there
- **WHEN** S3 has the refused file at once at the second request
- **THEN** the `.sent` file stays, and no email comes for that basket again

## MODIFIED Requirements

### Requirement: Restore again
When restored copies ended before they were downloaded, or S3 refused to restore files, the page of the request SHALL offer to put those files back in the open basket. Only files that are still archived SHALL be offered, and the page SHALL say how many are not in the archive any more. This SHALL request nothing.

#### Scenario: Copy ended
- **WHEN** the restored copies of 2 files ended and the user presses the button
- **THEN** the 2 files are in the open basket, the Restore page shows the price, and nothing is requested

#### Scenario: Deleted meanwhile
- **WHEN** S3 refused 2 files, and one of them was deleted from the archive since
- **THEN** the page offers to put 1 file back, and says that 1 file is not in the archive any more
