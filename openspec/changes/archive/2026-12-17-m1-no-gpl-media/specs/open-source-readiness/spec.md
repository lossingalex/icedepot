## ADDED Requirements

### Requirement: Limitations in the README
`README.md` SHALL have a Limitations section saying that on Windows and Linux HEIC photos get no thumbnail and videos get one only with ffmpeg, that IceDepot does not bundle ffmpeg because common ffmpeg builds and the HEIC and H.265 codecs are under the GPL, how to install ffmpeg (system-wide or with `uv sync --extra video`), and that macOS has no such limitation.

#### Scenario: Windows user without video thumbnails
- **WHEN** a Windows user reads why their videos have no preview
- **THEN** the README's Limitations section explains the reason and gives the install steps
