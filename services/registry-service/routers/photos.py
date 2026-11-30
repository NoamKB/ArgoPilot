import logging
from uuid import UUID

import boto3
from botocore.exceptions import BotoCoreError, ClientError
from fastapi import APIRouter, UploadFile, Response, HTTPException

from config import Settings
from db import DbConnection
from repositories import photos as photo_repository
from routers.plots import get_plot_or_404
from schemas import PhotoUploaded

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/v1/plots", tags=["photos"])

ALLOWED_CONTENT_TYPES = {"image/jpeg", "image/png", "image/webp"}
MAX_PHOTO_BYTES = 5 * 1024 * 1024  # 5 MB


def storage_unavailable() -> HTTPException:
    return HTTPException(status_code=503, detail="Photo storage unavailable")


def get_storage_settings() -> tuple[str, str]:
    """The bucket and region, read on every request. Without both, photos are unavailable."""
    settings = Settings()
    if not settings.aws_s3_bucket or not settings.aws_region:
        logger.warning("Photo storage is not configured: set AWS_S3_BUCKET and AWS_REGION")
        raise storage_unavailable()
    return settings.aws_s3_bucket, settings.aws_region


@router.post("/{plot_id}/photo", status_code=201, response_model=PhotoUploaded)
def upload_photo(plot_id: UUID, file: UploadFile, conn: DbConnection):
    plot = get_plot_or_404(conn, plot_id)

    # Check the file before calling S3. Read at most one byte over the limit to detect a large file.
    if file.content_type not in ALLOWED_CONTENT_TYPES:
        raise HTTPException(status_code=422, detail="File must be image/jpeg, image/png or image/webp")
    data = file.file.read(MAX_PHOTO_BYTES + 1)
    if not data:
        raise HTTPException(status_code=422, detail="File is empty")
    if len(data) > MAX_PHOTO_BYTES:
        raise HTTPException(status_code=422, detail="File is larger than 5 MB")

    bucket, region = get_storage_settings()
    key = f"{plot['farm_id']}/{plot_id}/photo"
    try:
        # Created per request, not at import time: boto3 finds the credentials when it is called.
        s3 = boto3.client("s3", region_name=region)
        s3.put_object(Bucket=bucket, Key=key, Body=data, ContentType=file.content_type)
    except (BotoCoreError, ClientError) as exc:
        # The database is not touched, so a previous photo's key stays as it was.
        logger.exception("Photo upload to S3 failed for key %s", key)
        raise storage_unavailable() from exc

    photo_repository.save_photo(conn, str(plot_id), key, file.content_type)
    return {"plot_id": plot_id, "key": key, "content_type": file.content_type}


@router.get("/{plot_id}/photo")
def download_photo(plot_id: UUID, conn: DbConnection):
    get_plot_or_404(conn, plot_id)
    
    photo = photo_repository.get_photo(conn, str(plot_id))
    if not photo:
        raise HTTPException(status_code=404, detail="Photo not found")
    
    # get the bucket and the region (503 if they are missing)
    bucket, region = get_storage_settings()
    
    # download the object from S3; on any boto3 error, log it and answer 503
    try:
        s3 = boto3.client("s3", region_name=region)
        s3_response = s3.get_object(Bucket=bucket, Key=photo["key"])
        photo_data = s3_response['Body'].read()
    except (BotoCoreError, ClientError) as exc:
        logger.exception("Photo download from S3 failed for key %s", photo["key"])
        raise storage_unavailable() from exc

    # return the bytes with the stored content type
    return Response(content=photo_data, media_type=photo["content_type"])