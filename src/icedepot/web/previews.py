# SPDX-License-Identifier: Apache-2.0
"""The preview route: thumbnails, photo previews and video clips, without a restore.

specs/preview-viewing. ``GET /previews/<sha256>/<variant>`` serves the local cached copy with
byte ranges (browsers need them to play and seek in a clip). AWS is reached only on a cache
miss, through one connection made on first use and kept for the run of the server.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any

from fastapi import FastAPI
from fastapi.responses import FileResponse, PlainTextResponse, Response

from icedepot.core import auth, catalog, preview_cache, previews

log = logging.getLogger(__name__)

Connect = Callable[[], auth.Connection]

# What the page is told. Fixed texts: an error's own text (paths, S3 details) goes to the
# server's log only, never into a response.
NOT_FOUND = "No such preview."
NOT_SIGNED_IN = (
    "Not signed in, and this preview is not saved on this computer yet. "
    "Sign in and reload the page."
)
OTHER_BUCKET = "This file is archived in another bucket than the one you are signed in to."
NOT_FETCHED = (
    "This preview cannot be fetched from the bucket right now. "
    "The details are in the terminal window where IceDepot runs."
)
NO_CATALOG = (
    "The catalog cannot be read right now. "
    "The details are in the terminal window where IceDepot runs."
)
OpenCatalog = Callable[[], catalog.Catalog]


class PreviewSource:
    """Where previews come from: the catalog, the local cache and, on a miss, the bucket."""

    def __init__(
        self,
        connect: Connect = auth.connect,
        open_catalog: OpenCatalog = catalog.open_read_only,
        root: Path | None = None,
        keeper: preview_cache.Keeper | None = None,
    ) -> None:
        self._connect = connect
        self.open_catalog = open_catalog
        self.root = root
        self.keeper = keeper or preview_cache.Keeper(root)
        self._lock = threading.Lock()
        self._client: Any = None
        self._bucket: str | None = None

    def s3_for(self, bucket: str) -> Any:
        """An S3 client for ``bucket``, signing in on first use. Raises PreviewError."""
        with self._lock:
            if self._client is None:
                connection = self._connect()
                if connection.state is not auth.SignIn.READY or connection.bucket is None:
                    raise previews.NotSignedIn(NOT_SIGNED_IN)
                self._client = connection.client("s3")
                self._bucket = connection.bucket
            if bucket != self._bucket:
                raise previews.OtherBucket(bucket, self._bucket)
            return self._client

    def forget(self) -> None:
        """Sign in again on the next miss (after an S3 error, the sign-in may have ended)."""
        with self._lock:
            self._client = None
            self._bucket = None


def _text(message: str, code: int) -> PlainTextResponse:
    return PlainTextResponse(message + "\n", code)


def add_preview_routes(app: FastAPI, source: PreviewSource) -> None:
    @app.get("/previews/{sha256}/{variant}")
    def preview(sha256: str, variant: str) -> Response:
        if not previews.valid(sha256, variant):
            return _text(NOT_FOUND, 404)
        try:
            with source.open_catalog() as archive_catalog:
                path = previews.fetch(
                    archive_catalog,
                    sha256,
                    variant,
                    s3_for=source.s3_for,
                    root=source.root,
                    saved=source.keeper.saved,
                )
        except previews.NotFound:
            return _text(NOT_FOUND, 404)
        except previews.OtherBucket as error:
            log.warning("Preview %s/%s: %s", sha256, variant, error)
            return _text(OTHER_BUCKET, 409)
        except previews.NotSignedIn:
            source.forget()
            return _text(NOT_SIGNED_IN, 503)
        except previews.PreviewError as error:
            log.warning("Preview %s/%s not fetched: %s", sha256, variant, error)
            source.forget()
            return _text(NOT_FETCHED, 502)
        except catalog.CatalogError as error:
            log.warning("Preview %s/%s: catalog not read: %s", sha256, variant, error)
            return _text(NO_CATALOG, 503)
        # The usual ETag comes from the file's time, which changes when the copy is marked as used:
        # a browser playing a clip would think that it is another one.
        return FileResponse(
            path,
            media_type=previews.content_type(variant),
            headers={"etag": f'"{sha256}-{variant}"'},
        )
