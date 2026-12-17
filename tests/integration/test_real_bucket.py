# SPDX-License-Identifier: Apache-2.0
"""Real-bucket smoke test. Runs only on the maintainer's machine, with ICEDEPOT_TEST_BUCKET set.

It uses the maintainer's own AWS sign-in. The health test only reads the bucket's settings.
The upload test writes two small objects under ``_test/<unique id>/`` in Deep Archive, away
from the archived files in ``data/``, and checks what S3 stored. They stay there (IceDepotUser
may not delete them; the admin role can): S3 bills each as at least 40 KB for 180 days, a
fraction of a cent.
"""

import hashlib
import os
import secrets
from pathlib import Path

import pytest

from icedepot.core import auth, config, health, storage


@pytest.mark.aws
def test_health_check_on_the_real_bucket() -> None:
    connection = auth.connect(settings=config.load())
    assert connection.state is auth.SignIn.READY, connection
    expected = os.environ["ICEDEPOT_TEST_BUCKET"]
    assert connection.bucket == expected
    assert connection.identity is not None
    results = health.check_bucket(
        connection.client("s3"), expected, connection.region, connection.identity.account_id
    )
    assert not health.has_problem(results), results


@pytest.mark.aws
def test_upload_and_verify_on_the_real_bucket(tmp_path: Path) -> None:
    """Full-object CRC64NVME, single and multipart, and If-None-Match on S3 itself."""
    connection = auth.connect(settings=config.load())
    assert connection.state is auth.SignIn.READY, connection
    bucket = os.environ["ICEDEPOT_TEST_BUCKET"]
    s3 = connection.client("s3")
    prefix = f"_test/{secrets.token_hex(8)}/"
    for name, content in (
        ("small.txt", b"IceDepot real-bucket test\n"),
        ("parts.bin", os.urandom(storage.MIN_PART_SIZE + 1000)),
    ):
        path = tmp_path / name
        path.write_bytes(content)
        st = path.stat()
        values = {
            "sha256": hashlib.sha256(content).hexdigest(),
            "size": st.st_size,
            "mtime_ns": st.st_mtime_ns,
        }
        sent = storage.upload(
            s3,
            bucket,
            prefix + name,
            path,
            batch_id="real-bucket-test",
            part_size=storage.MIN_PART_SIZE,
            **values,
        )
        stored = storage.head(s3, bucket, prefix + name)
        assert stored is not None
        assert stored.checksum_type == storage.FULL_OBJECT
        problems = storage.differences(
            stored, size=st.st_size, sha256=values["sha256"], crc64nvme=sent.crc64nvme
        )
        assert problems == []
        with pytest.raises(storage.KeyTaken):
            storage.upload(s3, bucket, prefix + name, path, batch_id="again", **values)
