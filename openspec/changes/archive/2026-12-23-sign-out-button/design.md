# Design

## Keys in memory

`auth.connect` gives sessions whose keys renew themselves. A sign-out must also stop those, wherever they are held: the previews' client, a look at AWS under way, a download, an upload.

Every session made by `core/auth.py` gets a handler on botocore's `before-call` and `before-send` events: before the keys are renewed, and again before each request leaves, because botocore goes on with the keys it has when a renewal fails. The handler compares the number of sign-outs when the session was made with the number now, and raises `SignedOut` when it changed. `auth.let_go()` adds one. So one call stops every client ever made, without a list of them. `SignedOut` is a `BotoCoreError`, which the callers already handle like a lost connection; messages say "You signed out of AWS".

The same handler is on `after-call` of AWS's sign-in service: a renewal whose answer arrives after the sign-out is refused before botocore writes it, so it cannot bring the file back.

A request that AWS already answers goes to its end. That is at most the file being downloaded, or a few parts of an upload.

## Order

1. Look for the AWS CLI. When it is missing or too old, nothing is stopped and nothing changes.
2. Stop the upload, and hold back those that wait. Wait until nothing writes to the archive, at most 60 seconds, the same limit as when the system stops IceDepot. A delete does not run in the runner, but it holds the archive lock, so `core/marker.py` knows the locks of this process. Then give all of them back and refuse the keys, which ends the work. An upload that is cut cannot write its manifest: its batch stays unfinished, and the next run writes it.
3. Take the place of the one writer, so that no upload, sync or audit starts in between.
4. Refuse the keys in memory, run `aws logout`, and check that the file is gone. Meanwhile `auth.connect` finds nobody signed in: a page could otherwise renew the sign-in it still finds, and botocore would save it after the check. Another program may have renewed the sign-in at that moment and written the file again: then once more. If it is still there, the page says that it did not work.
5. Ask AWS again, so that all pages know. An answer to a question from before the sign-out is not kept.

When IceDepot itself is stopped during step 2, it removes the file at once and leaves the upload its keys, so that it can still give the lock back.

## One at a time

Signing in and signing out exclude each other: the sign-in desk is held while signing out.
