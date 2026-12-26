# move-files Specification Delta

## MODIFIED Requirements

### Requirement: Move page
"Move to…" for ticked files and folders and in the viewer, and "Move this folder" on a folder's page, SHALL open a page that names what will move and shows all folders to choose one, with a field for a new folder in it. Showing the page SHALL change nothing. It SHALL work with the keyboard and without JavaScript. After a refused move, the page SHALL keep what was chosen and say why. An error's own text SHALL NOT be shown.

#### Scenario: Ticked files
- **WHEN** the user ticks 3 files, presses "Move to…" and chooses `Family`
- **THEN** the page they were ticked on is shown again, with "3 files moved to Family"

#### Scenario: Ticked folders
- **WHEN** the user ticks `trips/Samui` and `trips/Alps`, presses "Move to…" and chooses `Family`
- **THEN** their files show in `Family/Samui` and `Family/Alps`, and one "Undo" brings both folders back

#### Scenario: One folder into another ticked one
- **WHEN** the user ticks `Samui` and `Alps` and chooses `Alps`
- **THEN** nothing is moved, and the message says that a folder cannot be moved into itself

#### Scenario: Cancelled
- **WHEN** the user opens "Move this folder" and presses "Cancel"
- **THEN** the same folder is shown again

#### Scenario: Signed out
- **WHEN** the user sends the form while signed out
- **THEN** nothing is moved, and the page keeps the choices and leads to the sign-in

### Requirement: Drag and drop
On the folder pages, a file, a subfolder or a folder of the tree SHALL be movable by dragging it onto a folder of the page, of the tree or of the path in the header. Dragging a ticked file or folder SHALL move everything ticked on the page. The folder under the pointer SHALL be marked, and one that something dragged cannot go into SHALL NOT be. A closed branch of the tree SHALL open when the pointer stays on it.

#### Scenario: Onto the tree
- **WHEN** the user ticks two files and drags one of them onto `Family` in the tree
- **THEN** both files show in `Family`

#### Scenario: Folder and file together
- **WHEN** the user ticks the folder `Samui` and a file, and drags the folder onto `Family`
- **THEN** both show in `Family`

#### Scenario: Onto a ticked folder
- **WHEN** the user ticks the folders `Samui` and `Alps` and drags one over the other
- **THEN** it is not marked, and dropping there moves nothing
