"""Workflow step 1 - reject anything that is not a reasonable JPEG/PNG/WebP image."""
import io
import os

import boto3
from PIL import Image

s3 = boto3.client("s3")
MAX_BYTES = int(os.environ.get("MAX_UPLOAD_MB", "10")) * 1024 * 1024
ALLOWED_TYPES = {"image/jpeg", "image/png", "image/webp"}
ALLOWED_FORMATS = {"JPEG", "PNG", "WEBP"}
Image.MAX_IMAGE_PIXELS = 50_000_000  # guards against decompression bombs


class InvalidImageError(Exception):
    """Permanent failure - the Step Functions workflow does not retry it."""


def handler(event, context):
    bucket, key = event["bucket"], event["key"]

    head = s3.head_object(Bucket=bucket, Key=key)
    size = head["ContentLength"]
    if size > MAX_BYTES:
        raise InvalidImageError(f"File is {size} bytes; the limit is {MAX_BYTES}.")
    if head.get("ContentType") not in ALLOWED_TYPES:
        raise InvalidImageError(f"Content type {head.get('ContentType')} is not allowed.")

    data = s3.get_object(Bucket=bucket, Key=key)["Body"].read()
    try:
        with Image.open(io.BytesIO(data)) as img:
            img.verify()
        with Image.open(io.BytesIO(data)) as img:
            fmt, (width, height) = img.format, img.size
    except Exception as exc:
        raise InvalidImageError("The file is not a readable image.") from exc

    if fmt not in ALLOWED_FORMATS:
        raise InvalidImageError(f"Image format {fmt} is not supported.")

    return {
        "imageId": event["imageId"],
        "bucket": bucket,
        "key": key,
        "format": fmt,
        "width": width,
        "height": height,
        "sizeBytes": size,
    }
