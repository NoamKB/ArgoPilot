from unittest.mock import patch

import boto3
import pytest
from botocore.exceptions import EndpointConnectionError
from moto import mock_aws

from db import get_engine
from repositories import photos as photo_repository
from routers.photos import MAX_PHOTO_BYTES
from test_plots import DEMO_FARM_ID, NORTH_BLOCK_ID, UNKNOWN_ID

BUCKET = "test-photos"
REGION = "us-east-1"
PHOTO_URL = f"/v1/plots/{NORTH_BLOCK_ID}/photo"
PHOTO_KEY = f"{DEMO_FARM_ID}/{NORTH_BLOCK_ID}/photo"
PNG = b"\x89PNG\r\n\x1a\n fake png bytes"
JPEG = b"\xff\xd8\xff fake jpeg bytes"

# Every boto3 call goes through this method, so patching it simulates S3 being unreachable.
S3_CALL = "botocore.client.BaseClient._make_api_call"
S3_UNREACHABLE = EndpointConnectionError(endpoint_url="https://s3.amazonaws.com")


@pytest.fixture
def s3(tmp_path, monkeypatch):
    """A fake S3 (moto) with an empty bucket, and the settings that point the service at it."""
    # Fake credentials only. The real ~/.aws files are replaced by paths that do not exist,
    # so no test can reach the real AWS account.
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "testing")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "testing")
    monkeypatch.delenv("AWS_SESSION_TOKEN", raising=False)
    monkeypatch.delenv("AWS_PROFILE", raising=False)
    monkeypatch.setenv("AWS_SHARED_CREDENTIALS_FILE", str(tmp_path / "no-credentials"))
    monkeypatch.setenv("AWS_CONFIG_FILE", str(tmp_path / "no-config"))
    # An environment variable wins over .env, so a developer's real bucket is never used.
    monkeypatch.setenv("AWS_S3_BUCKET", BUCKET)
    monkeypatch.setenv("AWS_REGION", REGION)
    with mock_aws():
        s3 = boto3.client("s3", region_name=REGION)
        s3.create_bucket(Bucket=BUCKET)
        yield s3


def upload(client, content=PNG, content_type="image/png", url=PHOTO_URL):
    return client.post(url, files={"file": ("photo", content, content_type)})


def keys_in_bucket(s3) -> list[str]:
    return [obj["Key"] for obj in s3.list_objects_v2(Bucket=BUCKET).get("Contents", [])]


def object_in_bucket(s3) -> tuple[bytes, str]:
    obj = s3.get_object(Bucket=BUCKET, Key=PHOTO_KEY)
    return obj["Body"].read(), obj["ContentType"]


def photo_row(database_url) -> dict | None:
    with get_engine(database_url).connect() as conn:
        return photo_repository.get_photo(conn, NORTH_BLOCK_ID)


# --- POST ---


def test_upload_photo_returns_201_and_stores_it(client, seeded_db, s3):
    response = upload(client)

    assert response.status_code == 201
    assert response.json() == {"plot_id": NORTH_BLOCK_ID, "key": PHOTO_KEY, "content_type": "image/png"}
    assert object_in_bucket(s3) == (PNG, "image/png")
    assert photo_row(seeded_db) == {"plot_id": NORTH_BLOCK_ID, "key": PHOTO_KEY, "content_type": "image/png"}


def test_second_upload_replaces_the_photo(client, seeded_db, s3):
    upload(client, PNG, "image/png")

    response = upload(client, JPEG, "image/jpeg")

    assert response.status_code == 201
    assert keys_in_bucket(s3) == [PHOTO_KEY]
    assert object_in_bucket(s3) == (JPEG, "image/jpeg")
    assert photo_row(seeded_db)["content_type"] == "image/jpeg"


def test_upload_photo_of_exactly_5_mb_is_accepted(client, s3):
    response = upload(client, b"x" * MAX_PHOTO_BYTES)

    assert response.status_code == 201


def test_upload_photo_for_unknown_plot_returns_404(client, s3):
    response = upload(client, url=f"/v1/plots/{UNKNOWN_ID}/photo")

    assert response.status_code == 404
    assert response.json() == {"detail": "Plot not found"}
    assert keys_in_bucket(s3) == []


@pytest.mark.parametrize(
    ("content", "content_type", "detail"),
    [
        (PNG, "text/plain", "File must be image/jpeg, image/png or image/webp"),
        (b"", "image/png", "File is empty"),
        (b"x" * (MAX_PHOTO_BYTES + 1), "image/png", "File is larger than 5 MB"),
    ],
)
def test_upload_bad_file_returns_422_without_calling_s3(client, seeded_db, s3, content, content_type, detail):
    response = upload(client, content, content_type)

    assert response.status_code == 422
    assert response.json() == {"detail": detail}
    assert keys_in_bucket(s3) == []
    assert photo_row(seeded_db) is None


def test_upload_photo_returns_503_when_s3_is_unreachable(client, seeded_db, s3):
    upload(client, PNG, "image/png")

    with patch(S3_CALL, side_effect=S3_UNREACHABLE):
        response = upload(client, JPEG, "image/jpeg")

    assert response.status_code == 503
    assert response.json() == {"detail": "Photo storage unavailable"}
    # The previous photo is untouched, in S3 and in the database.
    assert object_in_bucket(s3) == (PNG, "image/png")
    assert photo_row(seeded_db)["content_type"] == "image/png"


@pytest.mark.parametrize("setting", ["AWS_S3_BUCKET", "AWS_REGION"])
def test_upload_photo_returns_503_without_storage_settings(client, seeded_db, s3, monkeypatch, setting):
    monkeypatch.setenv(setting, "")

    response = upload(client)

    assert response.status_code == 503
    assert response.json() == {"detail": "Photo storage unavailable"}
    assert keys_in_bucket(s3) == []
    assert photo_row(seeded_db) is None


# --- GET ---


def test_download_photo_returns_the_stored_bytes(client, s3):
    upload(client, PNG, "image/png")

    response = client.get(PHOTO_URL)

    assert response.status_code == 200
    assert response.content == PNG
    assert response.headers["content-type"] == "image/png"


def test_download_photo_for_unknown_plot_returns_404(client, s3):
    response = client.get(f"/v1/plots/{UNKNOWN_ID}/photo")

    assert response.status_code == 404
    assert response.json() == {"detail": "Plot not found"}


def test_download_photo_before_any_upload_returns_404(client, s3):
    response = client.get(PHOTO_URL)

    assert response.status_code == 404
    assert response.json() == {"detail": "Photo not found"}


def test_download_photo_returns_503_when_s3_is_unreachable(client, s3):
    upload(client)

    with patch(S3_CALL, side_effect=S3_UNREACHABLE):
        response = client.get(PHOTO_URL)

    assert response.status_code == 503
    assert response.json() == {"detail": "Photo storage unavailable"}


@pytest.mark.parametrize("setting", ["AWS_S3_BUCKET", "AWS_REGION"])
def test_download_photo_returns_503_without_storage_settings(client, s3, monkeypatch, setting):
    upload(client)
    monkeypatch.setenv(setting, "")

    response = client.get(PHOTO_URL)

    assert response.status_code == 503
    assert response.json() == {"detail": "Photo storage unavailable"}


# --- Deleting the plot ---


def test_deleting_a_plot_deletes_its_photo_row(client, seeded_db, s3):
    upload(client)

    assert client.delete(f"/v1/plots/{NORTH_BLOCK_ID}").status_code == 204

    assert photo_row(seeded_db) is None
    # The object stays in S3: the service never deletes objects.
    assert keys_in_bucket(s3) == [PHOTO_KEY]
