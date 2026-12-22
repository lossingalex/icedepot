## ADDED Requirements

### Requirement: No console windows on Windows
On Windows, IceDepot SHALL start console programs (ffmpeg, ffprobe, PowerShell, schtasks) without a console window, so none opens while the background service works.

#### Scenario: Video thumbnail in the background
- **WHEN** the background service makes a video thumbnail with ffmpeg on Windows
- **THEN** no window opens
