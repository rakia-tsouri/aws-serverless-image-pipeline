"""Workflow step 2 - resize one variant of the image."""
import io
import os

import boto3
from PIL import Image, ImageOps

s3 = boto3.client("s3")
PROCESSED_BUCKET = os.environ["PROCESSED_BUCKET"]

VARIANTS = {
    "thumbnail": {"max_side": 320, "prefix": "thumbs", "quality": 80},
    "web": {"max_side": 1280, "prefix": "web", "quality": 85},
}


def handler(event, context):
    config = VARIANTS[event["variant"]]
    body = s3.get_object(Bucket=event["bucket"], Key=event["key"])["Body"].read()

    with Image.open(io.BytesIO(body)) as source:
        image = ImageOps.exif_transpose(source)
    image.thumbnail((config["max_side"], config["max_side"]), Image.LANCZOS)

    if image.mode not in ("RGB", "RGBA"):
        image = image.convert("RGB")

    buffer = io.BytesIO()
    image.save(buffer, "WEBP", quality=config["quality"])

    out_key = f"{config['prefix']}/{event['imageId']}.webp"
    s3.put_object(
        Bucket=PROCESSED_BUCKET,
        Key=out_key,
        Body=buffer.getvalue(),
        ContentType="image/webp",
        CacheControl="public, max-age=31536000, immutable",
    )
    return {"variant": event["variant"], "key": out_key, "width": image.width, "height": image.height}
