# SPDX-License-Identifier: Apache-2.0
"""Real-bucket smoke test. Runs only on the maintainer's machine, with ICEDEPOT_TEST_BUCKET set.

It uses the maintainer's own AWS sign-in and only reads the bucket's settings.
"""

import os

import pytest

from icedepot.core import auth, config, health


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
