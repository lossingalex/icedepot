## ADDED Requirements

### Requirement: No code path deletes local files
A test SHALL fail if the source code calls a function that deletes, moves, renames or trashes a file (for example `os.remove`, `os.unlink`, `os.rename`, `os.replace`, `shutil.rmtree`, `shutil.move`, `Path.unlink`, `Path.rename`, `Path.replace`, or anything from `send2trash`). The only exception is IceDepot's own settings file in the app data folder, which is replaced in one step when saved; every exception SHALL be named in the test.

#### Scenario: A delete call is added
- **WHEN** code under `src/icedepot` calls `os.remove` or `Path.unlink`
- **THEN** the test fails and names the file and line, also when the module is imported under another name (`import shutil as sh`)
