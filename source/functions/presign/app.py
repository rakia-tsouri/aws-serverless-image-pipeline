"""POST /api/uploads - create the DynamoDB record and return a pre-signed S3 POST."""
import json
import os
import re
import uuid
from datetime import datetime, timezone

import boto3

BUCKET = os.environ["SOURCE_BUCKET"]
MAX_BYTES = int(os.environ.get("MAX_UPLOAD_MB", "10")) * 1024 * 1024
ALLOWED_TYPES = {"image/jpeg", "image/png", "image/webp"}

s3 = boto3.client("s3")
table = boto3.resource("dynamodb").Table(os.environ["TABLE_NAME"])


def _response(status, body):
    return {
        "statusCode": status,
        "headers": {"Content-Type": "application/json"},
        "body": json.dumps(body),
    }


def _safe_name(name):
    cleaned = re.sub(r"[^A-Za-z0-9._-]", "_", name or "")[-100:].strip("._")
    return cleaned or "image"


def handler(event, context):
    body = json.loads(event.get("body") or "{}")
    content_type = body.get("contentType", "")
    if content_type not in ALLOWED_TYPES:
        return _response(400, {"message": "Only JPEG, PNG and WebP images are accepted."})

    filename = _safe_name(body.get("filename"))
    image_id = uuid.uuid4().hex
    key = f"uploads/{image_id}/{filename}"

    upload = s3.generate_presigned_post(
        Bucket=BUCKET,
        Key=key,
        Fields={"Content-Type": content_type},
        Conditions=[
            {"Content-Type": content_type},
            ["content-length-range", 1, MAX_BYTES],
        ],
        ExpiresIn=300,
    )

    table.put_item(
        Item={
            "imageId": image_id,
            "status": "UPLOADING",
            "filename": filename,
            "originalKey": key,
            "createdAt": datetime.now(timezone.utc).isoformat(),
        }
    )
    return _response(201, {"imageId": image_id, "upload": upload})
