# phone-access Specification

## Purpose

Lets a phone on the home Wi-Fi add photos to the archive and look at what is archived, in its browser, only while a switch on the computer is on and after a password, and lets it do nothing else.

## ADDED Requirements

### Requirement: Off until turned on
A device other than the computer SHALL reach IceDepot only while the user has turned on the access over Wi-Fi in Settings. It SHALL be off at each start. The switch and the password SHALL be kept in memory only: never in a file, never in the log, and forgotten when IceDepot stops.

#### Scenario: After a start
- **WHEN** IceDepot starts, also after a run with the access on
- **THEN** a connection to its port on the computer's network address is refused

#### Scenario: Turned off
- **WHEN** the user turns the access off
- **THEN** the phone cannot connect any more, and its sign-in is worth nothing when the access is turned on again

### Requirement: Home network only
The access SHALL listen on one private IPv4 address of the computer, on the port of the local server, and never on all addresses. When the computer has several, the user SHALL choose. When it has none, or the address cannot be used, it SHALL stay off and say why. It SHALL refuse a visitor whose address is not private, and a request whose Host header is not the shown address, with its port.

#### Scenario: No private address
- **WHEN** the computer has only a public address and the user turns the access on
- **THEN** it stays off and Settings says that the computer is not on a home network

#### Scenario: Visitor from the internet
- **WHEN** a router forwards the port and a request comes from a public address
- **THEN** the answer is 403 with no IceDepot content

#### Scenario: Another network
- **WHEN** the computer moves to another network with the access on
- **THEN** nothing listens on its new address, and Settings says that the address changed and to turn the access off and on

### Requirement: Password
Every page but the sign-in page and the vendored files SHALL need a sign-in with the password. The sign-in SHALL be a random session of its own in an HttpOnly, SameSite=Strict cookie, not the token of the computer. The computer's own pages SHALL need no password. IceDepot SHALL propose `ice-` and 4 random letters or digits, new for each run, and the user SHALL be able to choose another one of 8 to 64 characters.

#### Scenario: Proposed password
- **WHEN** IceDepot starts
- **THEN** Settings proposes a password such as `ice-7kf3`, another one than at the last start

#### Scenario: Wrong password
- **WHEN** a phone sends a wrong password
- **THEN** it stays on the sign-in page, which says so, and gets no session

#### Scenario: Not signed in
- **WHEN** a device asks for a photo or sends a file without a session
- **THEN** it gets the sign-in page or status 401, and nothing is written

#### Scenario: Guessing
- **WHEN** 5 wrong passwords were sent
- **THEN** every further try is refused for 30 seconds, also with the right password

#### Scenario: Much guessing
- **WHEN** 30 wrong passwords were sent since the access was turned on
- **THEN** the access turns itself off, Settings says why and proposes a new password

#### Scenario: Session gone
- **WHEN** the access was turned off and on while the phone showed a page, and the phone sends a form or a file
- **THEN** it is led to the sign-in page

### Requirement: Limits for strangers
Before a sign-in, the computer SHALL read no more of a request than a form needs, SHALL refuse a body without a given length, SHALL keep at most 40 connections open, and SHALL end one that has not sent its request in 10 seconds or stays idle for a minute. The pages on the computer itself SHALL NOT share these connections.

#### Scenario: A body without a length
- **WHEN** a device that is not signed in sends a body in chunks without its length
- **THEN** the answer is 411 and nothing of it is kept

#### Scenario: Many idle connections
- **WHEN** a device opens 300 connections and sends nothing
- **THEN** the pages on the computer still answer, and the phone can sign in again within a minute

### Requirement: What a phone may do
A phone SHALL be able to look at the archived photos and videos through their previews, to send photos and videos, and to archive what it sent. It SHALL NOT be able to change a setting, delete, restore, share, move, sign in to AWS, see a folder of the computer, or archive anything it did not send. Pages for the phone SHALL show no local path, bucket name or account.

#### Scenario: Another page
- **WHEN** a signed-in phone asks for `/settings`, `/delete` or `/archive`
- **THEN** the answer is 404

#### Scenario: Look at the archive
- **WHEN** the phone opens Photos
- **THEN** it shows the archived photos and videos, newest first, and a tap shows one larger with its date

### Requirement: Send photos
The phone page SHALL send the chosen files one after the other and show how far it is. The computer SHALL write them into a new folder for each sending, in `IceDepot from phone` in the user's Pictures folder, and SHALL never write over a file. It SHALL take photos and videos only, and SHALL refuse a file that would leave less than 1 GB free.

#### Scenario: Two photos with one name
- **WHEN** the phone sends two files named `IMG_0001.HEIC`
- **THEN** both are kept, the second as `IMG_0001 (2).HEIC`

#### Scenario: A name with a path
- **WHEN** a request names a file `../../evil.jpg`
- **THEN** it is written as `evil.jpg` in the folder of that sending

#### Scenario: Not a photo
- **WHEN** the phone sends `notes.pdf`
- **THEN** it is refused with the reason, and the other files go on

### Requirement: Whole files only
A file SHALL get its name in the folder only when all of it arrived, with the size the phone gave. Until then it SHALL have no name on the disk, so that a sending that is cut off leaves nothing that looks like a photo. The page SHALL offer to send it again. A connection that is silent for 60 seconds SHALL count as ended. The computer SHALL not go to sleep on its own while files arrive.

#### Scenario: The connection ends
- **WHEN** the connection ends in the middle of the third of five photos
- **THEN** two are kept, the third is not in the folder, and the page offers to send the rest

#### Scenario: IceDepot stops while a photo arrives
- **WHEN** IceDepot stops while a photo is still coming over the Wi-Fi
- **THEN** the folder holds nothing of that photo

#### Scenario: The computer does not answer
- **WHEN** the phone's page asks how far the work is and gets no answer
- **THEN** it says that the computer does not answer, and goes on by itself once it does

### Requirement: Archive what was sent
When the files arrived, the computer SHALL read them as a review of its list, in the folder of the archive the user chose, and the phone SHALL show the number of files, their size and the cost. Nothing SHALL be uploaded to AWS before the user agrees to that review, on the phone or on the computer. The phone SHALL then show the upload and its end. Rules on files to leave out SHALL not count, as for other files chosen one by one.

#### Scenario: From the phone to Deep Archive
- **WHEN** 12 photos arrived and the user presses Archive on the phone
- **THEN** the computer uploads and verifies them, also with the phone's page closed, and the page says that 12 are in Deep Archive

#### Scenario: Not signed in to AWS
- **WHEN** the upload stops because nobody is signed in to AWS
- **THEN** the phone says to open IceDepot on the computer, without details, and the computer's page says what is wrong

#### Scenario: Sent twice
- **WHEN** a photo that is already archived is sent again
- **THEN** it is not uploaded a second time

### Requirement: Folder of the archive on the phone
The phone SHALL have the field of the archive page for the folder of the archive (specs/archive-folders), without the box that keeps a name, because photos have no folder on the phone.

#### Scenario: Folder of the archive
- **WHEN** the user types `photo/mobile` on the phone
- **THEN** the files are shown in `photo/mobile`, and the phone never sees a folder of the computer

### Requirement: The end is told as it is
The phone SHALL say "In Deep Archive" only for files the computer has just verified, or found in a list of the archive that was matched with the bucket in this run. Else it SHALL say when the computer last looked, and to keep the photos. The numbers of files archived, archived before, sent twice, not readable and not sent SHALL add up to the number of files chosen.

#### Scenario: An old list
- **WHEN** a photo is in the computer's list of the archive, and the list could not be matched with the bucket
- **THEN** the phone does not say that it is safe in Deep Archive, and says to keep it on the phone

### Requirement: Say what the phone leaves out
Before files are chosen, the page SHALL say that an iPhone sends a converted copy unless told otherwise, and how to send the original format and the place. After they arrived, it SHALL count them by type and say how many photos hold no place. No page for the phone SHALL say that a photo is safe to delete from the phone.

#### Scenario: Photos without a place
- **WHEN** 3 of 12 photos hold no place
- **THEN** the page says that 3 photos came without the place where they were taken

### Requirement: Say that it is not encrypted
Settings SHALL say, next to the switch, that the connection is not encrypted, that others on the same Wi-Fi could read the password and the pictures, and to use it at home only. The phone's sign-in page SHALL say it too.

#### Scenario: Before turning it on
- **WHEN** the user opens Settings
- **THEN** the warning is there before the access is on
