# aws-sign-in Specification

## ADDED Requirements

### Requirement: Sign out from the app
The page `/sign-out` SHALL say who this computer is signed in as and what signing out changes, and SHALL offer a button that runs the AWS CLI's `aws logout` for the profile IceDepot uses, and for no other. The menu, the health page and the sign-in page SHALL lead to it while somebody is signed in, also when AWS cannot be reached. IceDepot SHALL say "signed out" only after it checked that the sign-in is gone from this computer.

#### Scenario: Signing out
- **WHEN** the person presses **Sign out**
- **THEN** the sign-in of the profile is removed from this computer, the page says so, and the overview, the health page and the menu say that nobody is signed in

#### Scenario: Another profile
- **WHEN** another AWS profile of the computer is signed in as another user
- **THEN** it stays signed in

#### Scenario: Same user in two profiles
- **WHEN** another profile is signed in as the same user, so that both share one sign-in
- **THEN** the page names that profile before the person signs out

#### Scenario: Not removed
- **WHEN** the sign-in is still on the computer after `aws logout`
- **THEN** the page says that signing out did not work, and shows the command for a terminal

#### Scenario: AWS CLI missing
- **WHEN** the AWS CLI is not found or is too old
- **THEN** nothing is stopped or changed, and the page shows how to install it

### Requirement: Following a sign-out
The page SHALL show how far the sign-out is, also without JavaScript. It SHALL also show the `aws logout` command, for a terminal. A sign-in and a sign-out SHALL NOT run at the same time.

#### Scenario: Signing in meanwhile
- **WHEN** the button to sign in is pressed in another tab while the person is being signed out
- **THEN** no sign-in starts, and the page of the sign-out is shown

#### Scenario: Going back
- **WHEN** the person signs in again and then opens the address of the earlier sign-out, or signs out and opens that of the earlier sign-in
- **THEN** the page says who is signed in now, not what was so then

#### Scenario: Two tabs
- **WHEN** **Sign out** is pressed in two tabs
- **THEN** one sign-out runs, and both tabs show it

### Requirement: Keys in memory end with the sign-out
After a sign-out, IceDepot SHALL make no request to AWS with credentials it got before, also in work that already runs, and SHALL NOT let a renewal under way save the sign-in again. While the sign-in is being removed, no page SHALL sign in with it.

#### Scenario: Preview after signing out
- **WHEN** the person signs out and opens a photo whose preview is not on this computer
- **THEN** no request goes to the bucket, and the page says that nobody is signed in

#### Scenario: Restored file downloading
- **WHEN** a download of restored files is under way
- **THEN** it ends at most with the file it is reading, and can go on after a new sign-in

#### Scenario: Answer from before
- **WHEN** a question to AWS from before the sign-out is answered after it
- **THEN** no page and no menu shows the person as signed in again

### Requirement: Work under way at a sign-out
Before signing out, the page SHALL say which work under way it stops. An upload SHALL be stopped as with **Stop**: it ends the current file, writes its records and gives the archive lock back, and the uploads that wait SHALL wait for the person. A sync, an audit and a delete SHALL be waited for. Reading folders on this computer SHALL go on.

#### Scenario: Upload under way
- **WHEN** the person signs out while a folder is uploaded
- **THEN** the upload stops after the current file, the lock is given back, and only then is the sign-in removed

#### Scenario: Delete under way
- **WHEN** the person signs out while an archived file is being deleted
- **THEN** the sign-in is removed after the delete ended and gave the lock back

#### Scenario: Folder that waits
- **WHEN** a second folder waits for its upload
- **THEN** it does not start by itself, neither now nor after the next sign-in

### Requirement: Work that takes too long at a sign-out
When the work under way has not ended after 60 seconds, IceDepot SHALL give back every archive lock it holds, cut the work short and sign out. The next archive run SHALL write the records that a cut upload could not write.

#### Scenario: Very large file
- **WHEN** the current file is not finished after 60 seconds
- **THEN** the upload is cut short, the lock is given back, and the sign-in is removed

#### Scenario: Records of a cut upload
- **WHEN** files were archived before the upload was cut, and the person signs in and archives again
- **THEN** the manifest of the first run is written too, and an audit finds nothing missing

### Requirement: What AWS still knows
The page SHALL say, before and after signing out, that this removes the sign-in from this computer only, that AWS is not told, and that a copy made earlier would work until the sign-in ends. It SHALL show how an administrator of the account ends the session at AWS, and how to tell the sessions apart.

#### Scenario: Lost trust in a computer
- **WHEN** the person opens the part about AWS
- **THEN** it shows AWS's commands with the signed-in user filled in, and a link to AWS's page about sessions

### Requirement: Sign-ins IceDepot did not make
When the profile or the environment holds access keys, or the profile uses Identity Center, a role, a web identity or a credential process, the page SHALL offer no button, SHALL change nothing, and SHALL say which kind it is.

#### Scenario: Access keys
- **WHEN** the profile holds an access key
- **THEN** no command is started, and the page says so without showing any of it
