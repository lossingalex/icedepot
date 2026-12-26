# SPDX-License-Identifier: Apache-2.0
"""The help of the pages (specs/in-app-help): a panel with a few steps for each page, short
explanations of difficult words, and the links to the guide on GitHub.

Everything here is in the page itself, so it needs no script and no network. Only the links leave
the app, when the person opens them. The full guide is ``docs/guide``: a test checks that each
link leads to a heading there.
"""

from __future__ import annotations

from dataclasses import dataclass

from markupsafe import Markup

from icedepot.core.readme import PROJECT_URL

GUIDE_URL = f"{PROJECT_URL}/blob/main/docs/guide"
UPDATE_SETUP = f"{GUIDE_URL}/look-after.md#update-your-aws-setup"
USER_NAME_CHANGED = f"{GUIDE_URL}/look-after.md#if-you-cannot-sign-in-after-the-update"


@dataclass(frozen=True)
class Topic:
    """The help of a page. ``way`` is its picture: an icon and a word for each part."""

    title: str
    lede: str
    way: tuple[tuple[str, str], ...]
    steps: tuple[Markup, ...]
    page: str  # of the guide, with the heading
    notes: tuple[str, ...] = ()

    @property
    def link(self) -> str:
        return f"{GUIDE_URL}/{self.page}"


def _steps(*texts: str) -> tuple[Markup, ...]:
    return tuple(Markup(text) for text in texts)  # noqa: S704 - fixed texts of this file


TOPICS = {
    "overview": Topic(
        "How IceDepot works",
        "It keeps a copy of your photos and files in very cheap storage of your own at Amazon.",
        (("monitor", "Your computer"), ("upload", "Copied, checked"), ("snowflake", "Frozen")),
        _steps(
            "<strong>Archive</strong> a folder. You see the price before anything is uploaded.",
            "Look through it any time in <strong>Library</strong> and <strong>Folders</strong>.",
            "Need a file back? <strong>Restore</strong> it. That takes some hours, up to two days.",
        ),
        "README.md#four-things-to-know-first",
        ("IceDepot never deletes files on your computer. It only reads and copies them.",),
    ),
    "library": Topic(
        "Library",
        "Everything in your archive, the newest first.",
        (("search", "Find"), ("image", "Look"), ("download", "Get it back")),
        _steps(
            "Type a place, a year or a name in the search, such as <strong>samui 2019</strong>.",
            "Press a picture to see it larger. This is free, and there is no wait.",
            "To get files back, tick them and add them to the <strong>restore basket</strong>.",
        ),
        "browse.md#library-everything-by-date",
        ("You see small previews. The full files stay in Deep Archive.",),
    ),
    "folders": Topic(
        "Folders",
        "Sort your archive the way you like it.",
        (("file", "Take a file"), ("folder-input", "Drop it on a folder"), ("folder", "Sorted")),
        _steps(
            "Drag files or folders onto another folder. Or tick them, then press "
            "<strong>Move to…</strong>",
            "Press <strong>New folder</strong> to make an empty one.",
            "To get folders back, tick them and add them to the restore basket.",
        ),
        "browse.md#sort-files-into-other-folders",
        (
            "Moving only changes where IceDepot shows a file. Nothing changes in Deep Archive or "
            "on your computer.",
            "Files archived later show in the folder you archive them into, even if you moved it.",
            "Open in S3: only look there. No permission? Update your AWS setup.",
        ),
    ),
    "archive": Topic(
        "Archive a folder",
        "You choose, IceDepot shows the price, then you decide.",
        (("folder", "Choose"), ("receipt", "See the price"), ("upload", "Upload")),
        _steps(
            "<strong>Choose</strong> a folder of your computer, or just some files.",
            "Say in which <strong>IceDepot folder</strong> to save it. Untick the name next to it "
            "to go without a subfolder.",
            "Press <strong>Review</strong>. Nothing is uploaded before you agree to the price.",
        ),
        "archive.md#step-1-choose",
        ("First time? Take a small folder, to see how it goes.",),
    ),
    "run": Topic(
        "From review to clean up",
        "IceDepot reads the files, uploads them, and checks each one.",
        (("receipt", "Agree to the price"), ("upload", "Upload"), ("circle-check", "Checked")),
        _steps(
            "<strong>Review:</strong> look at the price, then press <strong>Upload</strong>.",
            "<strong>Upload:</strong> keep the computer on. You can close this tab, or pause.",
            "<strong>Clean up:</strong> the page says which files are safe to delete. Deleting "
            "them, or not, is up to you.",
        ),
        "archive.md#step-2-review",
        ("Stopped in the middle? Archive the same folder again: it goes on where it was.",),
    ),
    "restore": Topic(
        "Get files back",
        "Your files are frozen. Amazon needs some hours to thaw them.",
        (("images", "Pick files"), ("hourglass", "Wait"), ("download", "Download")),
        _steps(
            "In <strong>Library</strong> or <strong>Folders</strong>, add files to the basket.",
            "Here, choose how fast you need them. You see the price before you ask.",
            "Come back when they are ready, and press <strong>Download</strong>. Amazon sends you "
            "an e-mail, if you confirmed that in the setup.",
        ),
        "restore.md#1-fill-the-basket",
        ("The archive keeps its files. You download a copy that is there for a few days.",),
    ),
    "file": Topic(
        "One file",
        "What IceDepot knows about it, and what you can do with it.",
        (("image", "Look"), ("download", "Get it back"), ("share-2", "Share")),
        _steps(
            "<strong>Add to restore basket</strong> to get the full file back.",
            "<strong>Share</strong> makes a link that works for some hours.",
            "<strong>Move to…</strong> shows it in another folder.",
        ),
        "browse.md#see-one-file",
    ),
    "share": Topic(
        "Share a file",
        "A link that opens this one file, for a few hours.",
        (("image", "One file"), ("link", "A link"), ("clock", "Ends by itself")),
        _steps(
            "Choose a small preview, or the full file once it is restored.",
            "Choose how long the link works, and make it.",
            "Copy it at once and send it. IceDepot does not keep it.",
        ),
        "browse.md#share-a-photo-or-a-video",
        ("Anyone who has the link can open the file until the time is over.",),
    ),
    "delete": Topic(
        "Delete from the archive",
        "For files you do not want to keep any more.",
        (("folder", "Look twice"), ("key-round", "Confirm"), ("trash-2", "Gone for good")),
        _steps(
            "Read the list: it says what leaves the archive and what stays.",
            "Type the word to confirm, then press <strong>Delete</strong>.",
            "Files on your computer are not touched.",
        ),
        "look-after.md#delete-from-the-archive",
        (
            "This cannot be undone. If the archive is your only copy, the file is lost.",
            "Amazon still charges for the rest of the first 180 days of a file.",
        ),
    ),
    "health": Topic(
        "Is all well?",
        "Three things to look at from time to time. Green means all is well.",
        (("user", "Signed in"), ("shield-check", "Bucket safe"), ("list-tree", "List up to date")),
        _steps(
            "<strong>Bucket:</strong> your storage at Amazon is there, and closed to others.",
            "<strong>Catalog:</strong> press <strong>Sync now</strong> after you used another "
            "computer.",
            "<strong>Audit:</strong> once or twice a year, compare the list with what is stored.",
        ),
        "look-after.md#is-all-well",
    ),
    "sign-in": Topic(
        "Sign in to Amazon",
        "IceDepot uses your own account at Amazon Web Services (AWS).",
        (("monitor", "IceDepot"), ("external-link", "Amazon's page"), ("circle-check", "Back")),
        _steps(
            "Press the button. Amazon's own page opens in your browser.",
            "Sign in there as your IceDepot user, not as root.",
            "Come back to this page. It goes on by itself.",
        ),
        "get-started.md#sign-in",
        ("IceDepot never sees your password.",),
    ),
    "setup": Topic(
        "Set up your archive",
        "Once, about 15 minutes. After this, it is only choosing folders.",
        (("user", "An account"), ("archive", "Your storage"), ("log-in", "Sign in")),
        _steps(
            "Open the part that is not done yet, and follow its steps on Amazon's pages.",
            "Press <strong>I did this</strong>. The next part opens.",
            "Press <strong>Check again</strong> at the end: IceDepot looks if all is there.",
        ),
        "get-started.md#set-up-your-space-at-aws",
    ),
    "settings": Topic(
        "Settings",
        "The usual choices are fine for most people.",
        (("images", "Pictures kept here"), ("wifi", "Your phone"), ("file", "Files left out")),
        _steps(
            "<strong>Pictures:</strong> how much room the previews may take on this computer.",
            "<strong>Your phone:</strong> turn it on to add photos over your home Wi-Fi.",
            "<strong>Files to leave out</strong> of the archive, and how long one sign-in lets "
            "you <strong>delete</strong> from it.",
        ),
        "look-after.md#choose-how-much-room-the-pictures-take",
    ),
}

# The topic of each address, the longest first.
_PLACES = {
    "/library": "library",
    "/browse": "folders",
    "/move": "folders",
    "/archive": "archive",
    "/archive/run": "run",
    "/restore": "restore",
    "/file": "file",
    "/share": "share",
    "/delete": "delete",
    "/health": "health",
    "/unlock": "health",
    "/sign-in": "sign-in",
    "/sign-out": "sign-in",
    "/setup": "setup",
    "/settings": "settings",
}


def topic_of(path: str) -> Topic:
    """The help of the page at ``path``: how IceDepot works, when it has none of its own."""
    found = [place for place in _PLACES if path == place or path.startswith(f"{place}/")]
    return TOPICS[_PLACES[max(found, key=len)] if found else "overview"]


# The words of the guide's list that the pages cannot do without.
WORDS = {
    "deep-archive": (
        "Deep Archive",
        "The cheapest storage of Amazon. Files are frozen there: safe, but it takes hours to get "
        "one back.",
    ),
    "bucket": ("Bucket", "Your own storage space at Amazon. Only you can open it."),
    "catalog": (
        "Catalog",
        "The list of what is in your archive. It is on this computer, with a copy in the bucket.",
    ),
    "audit": (
        "Audit",
        "IceDepot compares its list with what Amazon really stores. It only reads.",
    ),
    "mfa": ("MFA", "A code from an app on your phone, asked besides your password."),
    "copies": ("Copies", "Files with the same content. Your archive stores them one time only."),
    "safe-to-delete": (
        "Safe to delete",
        "The file is in Deep Archive, was checked there, and has not changed on this computer "
        "since. You can delete it here, but you do not have to.",
    ),
    "bulk": ("Bulk", "The cheapest way. Your files are ready within 48 hours."),
    "standard": ("Standard", "The faster way. Your files are ready within 12 hours."),
}


def ask(word: str) -> Markup:
    """A small question mark after a difficult word. It opens the explanation of ``WORDS``.
    Once on a page for each word."""
    title, text = WORDS[word]
    return Markup(
        '<button type="button" class="ask" popovertarget="word-{0}" aria-label="What is {1}?">?'
        '</button><span class="tip" id="word-{0}" popover><strong>{1}</strong> {2}</span>'
    ).format(word, title, text)
