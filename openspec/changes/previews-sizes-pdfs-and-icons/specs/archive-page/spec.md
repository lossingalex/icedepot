## MODIFIED Requirements

### Requirement: Preview choices on the archive form
The archive form SHALL have two boxes, ticked by default: make previews of photos and PDFs, and make video preview clips. Under the first it SHALL offer two sizes, 512 pixels (selected by default) and 1024 pixels, and under the second two lengths at 480p, 5 seconds (selected by default) and 10 seconds. The plan's cost estimate and the upload SHALL follow them. A size or length the form does not offer SHALL be refused with the form shown again.

#### Scenario: Clips unticked
- **WHEN** the user unticks video preview clips and archives a folder with a video
- **THEN** the estimate counts no clip and the video gets no clip

#### Scenario: Larger previews chosen
- **WHEN** the user chooses 1024 pixels and 10 seconds and archives a folder with a photo and a video
- **THEN** the estimate names 1024 px photos and 10-second clips, the photo gets `p1024` and the video `clip480`
