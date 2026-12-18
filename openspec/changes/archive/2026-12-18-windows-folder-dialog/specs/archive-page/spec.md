## MODIFIED Requirements

### Requirement: Native folder dialog on macOS
On macOS the archive page SHALL offer a button that opens the system's folder dialog (`osascript` running `choose folder`, with no shell) and puts the chosen folder in the form. Cancelling the dialog SHALL leave the form as it was. On systems with no native folder dialog for IceDepot (Linux), no such button SHALL be shown and the pick route SHALL answer 404.

#### Scenario: Folder chosen in Finder
- **WHEN** the user on macOS presses the button and chooses a folder
- **THEN** the archive form shows that folder

#### Scenario: Dialog cancelled
- **WHEN** the user cancels the dialog
- **THEN** the form is unchanged and nothing is read

#### Scenario: Linux
- **WHEN** the user opens the archive page on Linux
- **THEN** no folder dialog button is shown

## ADDED Requirements

### Requirement: Native folder dialog on Windows
On Windows the archive page SHALL offer a **Choose a folder** button that opens Windows' folder dialog (PowerShell running `System.Windows.Forms.FolderBrowserDialog`, with fixed arguments and no shell, its output read as UTF-8) and puts the chosen folder in the form. Cancelling the dialog, a failure to start it, or no answer within 15 minutes SHALL leave the form as it was.

#### Scenario: Folder chosen on Windows
- **WHEN** the user on Windows presses the button and chooses a folder whose name has accents
- **THEN** the archive form shows that folder with its name unchanged

#### Scenario: Windows dialog cancelled
- **WHEN** the user cancels the Windows dialog
- **THEN** the form is unchanged and nothing is read

### Requirement: Drives in the folder browser on Windows
On Windows the folder browser SHALL also link to each drive of the computer (`C:\`, `D:\`...), so the user can open a folder on another drive. When the drives cannot be read, it SHALL show no drive links and still list the folder.

#### Scenario: Another drive on Windows
- **WHEN** the user on Windows opens the folder browser
- **THEN** the page links to each drive, and following one lists that drive's folders

#### Scenario: Drives cannot be read
- **WHEN** reading the list of drives fails
- **THEN** the page shows the folder without drive links
