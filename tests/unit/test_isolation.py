# SPDX-License-Identifier: Apache-2.0
"""Checks that the test setup keeps tests away from real AWS accounts (safety rule 1)."""

import os

import boto3
import pytest
from moto import mock_aws


def test_fake_credentials_are_active() -> None:
    assert os.environ["AWS_ACCESS_KEY_ID"] == "testing"
    assert "AWS_PROFILE" not in os.environ
    credentials = boto3.Session().get_credentials()
    assert credentials is not None
    assert credentials.access_key == "testing"


def test_real_aws_config_files_are_not_read() -> None:
    assert not os.path.exists(os.environ["AWS_CONFIG_FILE"])
    assert not os.path.exists(os.environ["AWS_SHARED_CREDENTIALS_FILE"])


@mock_aws
def test_moto_bucket_can_be_created() -> None:
    s3 = boto3.client("s3", region_name="us-east-1")
    s3.create_bucket(Bucket="icedepot-example-123456789012")
    names = [bucket["Name"] for bucket in s3.list_buckets()["Buckets"]]
    assert names == ["icedepot-example-123456789012"]


@pytest.mark.aws
def test_real_bucket_is_reachable() -> None:
    """Runs only when ICEDEPOT_TEST_BUCKET is set, with the maintainer's own credentials."""
    s3 = boto3.client("s3")
    s3.head_bucket(Bucket=os.environ["ICEDEPOT_TEST_BUCKET"])
