## MODIFIED Requirements

### Requirement: No code path deletes local files
A test SHALL fail if the source code calls a function that deletes, moves, renames or trashes a file (such as `os.remove`, `os.replace`, `shutil.rmtree`, `shutil.move`, `Path.unlink`, `Path.rename`, or anything from `send2trash`). The only exceptions are IceDepot's own settings file, replaced in one step when saved, its own LaunchAgent file, removed on uninstall, and the Photos import's own verified copies in its staging chunk folder; each SHALL be named in the test.

#### Scenario: A delete call is added
- **WHEN** code under `src/icedepot` calls `os.remove` or `Path.unlink`
- **THEN** the test fails and names the file and line, also when the module is imported under another name (`import shutil as sh`)

#### Scenario: The named exceptions
- **WHEN** the test reads `core/config.py`, `core/service.py` and `core/photos_import.py`
- **THEN** `config.py` holds one call that replaces the settings file, `service.py` one that removes the LaunchAgent file, and `photos_import.py` one that removes a staging copy and one that removes an empty staging folder
