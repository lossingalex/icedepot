# SPDX-License-Identifier: Apache-2.0
"""The preview route: thumbnails, photo previews and video clips, without a restore.

specs/preview-viewing. ``GET /previews/<sha256>/<variant>`` serves the local cached copy with
byte ranges (browsers need them to play and seek in a clip). AWS is reached only on a cache
miss, through one connection made on first use and kept for the run of the server.
"""

from __future__ import annotations

import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any

from fastapi import FastAPI
from fastapi.responses import FileResponse, PlainTextResponse, Response

from icedepot.core import auth, catalog, previews

Connect = Callable[[], auth.Connection]
OpenCatalog = Callable[[], catalog.Catalog]


class PreviewSource:
    """Where previews come from: the catalog, the local cache and, on a miss, the bucket."""

    def __init__(
        self,
        connect: Connect = auth.connect,
        open_catalog: OpenCatalog = catalog.open_read_only,
        root: Path | None = None,
    ) -> None:
        self._connect = connect
        self.open_catalog = open_catalog
        self.root = root
        self._lock = threading.Lock()
        self._client: Any = None
        self._bucket: str | None = None

    def s3_for(self, bucket: str) -> Any:
        """An S3 client for ``bucket``, signing in on first use. Raises PreviewError."""
        with self._lock:
            if self._client is None:
                connection = self._connect()
                if connection.state is not auth.SignIn.READY or connection.bucket is None:
                    raise previews.PreviewError(
                        "Not signed in, and this preview is not saved on this computer yet. "
                        "Sign in and reload the page."
                    )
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
            return _text("No such preview.", 404)
        try:
            with source.open_catalog() as archive_catalog:
                path = previews.fetch(
                    archive_catalog, sha256, variant, s3_for=source.s3_for, root=source.root
                )
        except previews.NotFound:
            return _text("No such preview.", 404)
        except previews.OtherBucket as error:
            return _text(str(error), 409)
        except previews.PreviewError as error:
            source.forget()
            return _text(str(error), 502)
        except catalog.CatalogError as error:
            return _text(str(error), 503)
        return FileResponse(path, media_type=previews.content_type(variant))
