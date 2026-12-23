# Design

## Two places per file

`objects` keeps `collection` and `rel_path`, where the file was archived from, and gets `shown_collection` and `shown_path`, empty for a file that was never moved. Two generated columns, `place_collection` and `place_path`, give the place shown, with an index; every page that lists or searches reads those.

What decides about local files or about the bucket keeps reading the path archived from: the archive plan, the safe-to-delete report, the audit, the delete plan and its keys, and the pairing of Live Photos. The search index holds both, so an old folder name still finds a file.

## A record for each move

The catalog alone would lose moves: when two computers both changed, the merge starts from one catalog and adds what the bucket's lists say, and a rebuild after a loss starts from an older copy. So a move first writes `_moves/<UTC time>-<6 hex>.jsonl.gz`, with one line for each file: its key and its new place. Then it changes the catalog. A record is never replaced.

A rebuild and a merge read the records in the order S3 received them, not by the clocks of the computers, and the last one wins for each file. A file archived again under the same key after its move is shown where it was archived. A record that cannot be read is reported and skipped, like a manifest.

## A catalog that misses records

A snapshot in the bucket does not always hold every move. An older IceDepot archives with its own catalog and saves it without places, a move can stop between its record and the catalog, and a computer updated after archiving sends a version 6 catalog that never saw a move. A version number would only catch the first.

So the catalog keeps the name of each record it followed, and the names travel with the snapshot. A sync lists `_moves/` when it is up to date, after a download and before an upload. When a name is missing, it reads all the records and follows them again in their order, since the missing one can be older than others. If the catalog changed, it is sent to the bucket, so the next computer gets it right at once.

Two rules keep this safe. Nothing is followed while S3 refuses one of the records, because an older place could then win over a newer one. And each step checks that the catalog knows the same records as before the listing, so a move made meanwhile is never undone.

One record holds the files, not "folder A became folder B". It is longer, but its meaning does not depend on what the folder held at that moment on that computer.

## No archive lock

The lock keeps two runs from writing the same files. A move only adds a record with a name of its own, so it needs no lock, and files can be moved while an upload runs. Two things follow:

- The catalog is written in steps of 10,000 files, so an upload that writes at the same time never waits long.
- A sync that started before the move could put an older catalog over it. It now checks, in the transaction that replaces the records, that they are still the ones it started from, and otherwise changes nothing and says to sync again.

After a move the page asks for a sync, so the other computers get it soon. During an upload that waits: the upload saves the catalog when it ends.

When the answer to the record is lost, the page must not say that nothing was moved: the next sync would move the files. The record's name is random, so S3 saying "taken" means that it has it, and after another error IceDepot asks S3 whether the record is there. Moves run one after the other inside the program, so the records reach the bucket in the order the catalog changed.

## Names

Names that differ only by case or by the way an accent is written are one name on most computers. A move uses the folder that is there already, and a file whose name is taken gets a number: `IMG_1 (2).jpg`. The files of a Live Photo, or a photo and its edits, share the name before the dot, so they are numbered together. Taken names are looked up once per folder, so moving 20,000 files stays under two seconds.

## Pages

`GET /move` and `POST /move` show the folders to choose from and change nothing; `POST /move/run` moves. Drag and drop sends the same form, so there is one way in. A form names each file by its key and content, as the other forms do. The last move is kept in memory for **Undo**; after a restart, **Put back** or a new move does the same.

Everything works without dragging: the tick boxes and the buttons lead to the page, which is a plain form with the tree as a set of choices, so it works with a keyboard, a screen reader, a phone and without JavaScript.
