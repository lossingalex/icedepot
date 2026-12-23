## MODIFIED Requirements

### Requirement: No code path deletes local files
A test SHALL fail if the source code calls a function that deletes, moves, renames or trashes a file (such as `os.remove`, `os.replace`, `shutil.rmtree`, `shutil.move`, `Path.unlink`, `Path.rename`, or anything from `send2trash`). Each exception SHALL be named in the test.

#### Scenario: A delete call is added
- **WHEN** code under `src/icedepot` calls `os.remove` or `Path.unlink`
- **THEN** the test fails and names the file and line, also when the module is imported under another name (`import shutil as sh`)

#### Scenario: The named exceptions
- **WHEN** the test reads `core/config.py`, `core/service.py`, `core/photos_import.py` and `core/preview_cache.py`
- **THEN** `config.py` holds one call that replaces the settings file, `service.py` one that removes the LaunchAgent file, `photos_import.py` one that removes a staging copy and one that removes an empty staging folder, and `preview_cache.py` one that removes a saved preview and one that removes its empty folder

## ADDED Requirements

### Requirement: Exceptions of the local delete check
The only calls that check SHALL allow are those on IceDepot's own files: its settings file, replaced in one step when saved; its LaunchAgent file, removed on uninstall; the Photos import's own verified copies in its staging chunk folder; and the copies of previews IceDepot downloaded into its own preview cache, removed to keep its size limit.

#### Scenario: Another delete in the web pages
- **WHEN** a page of the web app calls `Path.unlink`
- **THEN** the test fails, since no file under `web/` is among the exceptions
