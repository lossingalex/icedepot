## ADDED Requirements

### Requirement: No GPL code in the default install
IceDepot's required dependencies SHALL include no package under the GPL and no package whose wheels ship GPL binaries. ffmpeg SHALL be optional: found on the computer, or installed with the `video` extra (`imageio-ffmpeg`). A bundled installer SHALL NOT include the `video` extra. The source SHALL import no GPL package at module level.

#### Scenario: Default install
- **WHEN** IceDepot is installed without extras
- **THEN** no installed package is under the GPL, and the license check passes

#### Scenario: Opting into video thumbnails
- **WHEN** a user on Windows or Linux runs `uv sync --extra video`
- **THEN** `imageio-ffmpeg` is installed and IceDepot uses its ffmpeg for video thumbnails
