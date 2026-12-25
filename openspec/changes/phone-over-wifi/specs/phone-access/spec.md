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
- **THEN** the access turns itself off and Settings says why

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
A file SHALL count as arrived only when its size is the one the phone gave. Otherwise it SHALL be emptied and SHALL NOT be archived, and the page SHALL offer to send it again. The computer SHALL not go to sleep on its own while files arrive.

#### Scenario: The connection ends
- **WHEN** the connection ends in the middle of the third of five photos
- **THEN** two are kept, the third is not counted, and the page offers to send the rest

### Requirement: Archive what was sent
When the files arrived, the computer SHALL read them as a review of its list, with the collection the user wrote, and the phone SHALL show the number of files, their size and the cost. Nothing SHALL be uploaded to AWS before the user agrees to that review, on the phone or on the computer. The phone SHALL then show the upload and its end. Rules on files to leave out SHALL not count, as for other files chosen one by one.

#### Scenario: From the phone to Deep Archive
- **WHEN** 12 photos arrived and the user presses Archive on the phone
- **THEN** the computer uploads and verifies them, also with the phone's page closed, and the page says that 12 are in Deep Archive

#### Scenario: Not signed in to AWS
- **WHEN** the upload stops because nobody is signed in to AWS
- **THEN** the phone says to open IceDepot on the computer, without details, and the computer's page says what is wrong

#### Scenario: Sent twice
- **WHEN** a photo that is already archived is sent again
- **THEN** it is not uploaded a second time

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
