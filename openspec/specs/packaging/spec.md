# packaging Specification

## Purpose

Defines how IceDepot is built and installed while it is kept private and is not published to PyPI.

## Requirements

### Requirement: Installable wheel
`uv build` SHALL produce a wheel and an sdist that include the `icedepot` console command and every template and static file the web pages need.

#### Scenario: Wheel contents
- **WHEN** the package is built
- **THEN** the wheel contains the templates and static files and declares the `icedepot` console script

### Requirement: Run from a clone
In a clone of the repository, `uv run icedepot` SHALL start IceDepot with no other step than `uv sync`.

#### Scenario: Developer start
- **WHEN** the maintainer runs `uv sync` and then `uv run icedepot --version` in a clone
- **THEN** the version is printed

### Requirement: Install from the repository
IceDepot SHALL install and run from a local clone or a Git URL with `uv tool install <path-or-url>` or `uvx --from <path-or-url> icedepot`, in a fresh environment, without PyPI.

#### Scenario: Install from a local path
- **WHEN** the maintainer runs `uvx --from <path-to-clone> icedepot --version`
- **THEN** uv builds IceDepot from the clone and the version is printed

### Requirement: Nothing published
While the maintainer keeps IceDepot private, no workflow or script in the repository SHALL publish the package to PyPI or any other index.

#### Scenario: Workflows
- **WHEN** the workflows in `.github/workflows/` are read
- **THEN** none of them uploads a package

### Requirement: No GPL code in the default install
IceDepot's required dependencies SHALL include no package under the GPL and no package whose wheels ship GPL binaries. ffmpeg SHALL be optional: found on the computer, or installed with the `video` extra (`imageio-ffmpeg`). A bundled installer SHALL NOT include the `video` extra. The source SHALL import no GPL package at module level.

#### Scenario: Default install
- **WHEN** IceDepot is installed without extras
- **THEN** no installed package is under the GPL, and the license check passes

#### Scenario: Opting into video thumbnails
- **WHEN** a user on Windows or Linux runs `uv sync --extra video`
- **THEN** `imageio-ffmpeg` is installed and IceDepot uses its ffmpeg for video thumbnails

### Requirement: Apple Photos extra
The optional extra `apple-photos` SHALL install osxphotos on macOS only, and nothing on Windows and Linux. The source SHALL import osxphotos only inside the functions of the Apple Photos import, never at module level.

#### Scenario: Default install
- **WHEN** IceDepot is installed without extras
- **THEN** osxphotos is not installed and every command but the Photos import works
