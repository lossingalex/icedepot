## ADDED Requirements

### Requirement: Gallery page
`GET /gallery` SHALL show a search form and the matching files in the thumbnail grid with the lightbox, 200 files per page, with the number of files found. It SHALL search the catalog as catalog-search does, best match first when words are typed and newest first otherwise.

#### Scenario: Whole archive
- **WHEN** the user opens `/gallery` with nothing typed
- **THEN** every archived file is shown, newest first

#### Scenario: No match
- **WHEN** nothing matches the search
- **THEN** the page says that no archived file matches

### Requirement: Gallery search form
The gallery form SHALL take words (`q`), types (`type`, repeated), first and last capture day (`from`, `to`), smallest and largest size (`min_size`, `max_size`), camera, collection and order (`sort`), named as for `/api/search`. It SHALL be sent with GET, so it works without JavaScript, and SHALL keep the values it was sent with.

#### Scenario: Words and a type
- **WHEN** the user searches `samui` with the type Photos
- **THEN** only the photos with `samui` in their path are shown, and the box still holds `samui`

### Requirement: Gallery refusals
A wrong value in the gallery form SHALL get a 400 with the message, still showing the form.

#### Scenario: Wrong size
- **WHEN** the user asks for a smallest size of `lots`
- **THEN** the server answers 400 and the page names the value
