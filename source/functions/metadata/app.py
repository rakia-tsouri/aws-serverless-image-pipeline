"""Workflow step 2 - extract technical metadata (runs in parallel with the resize steps)."""
import io

import boto3
from PIL import Image, ImageOps

s3 = boto3.client("s3")


def handler(event, context):
    body = s3.get_object(Bucket=event["bucket"], Key=event["key"])["Body"].read()

    with Image.open(io.BytesIO(body)) as source:
        image_format = source.format
        image = ImageOps.exif_transpose(source)  # report the dimensions people actually see

    r, g, b = image.convert("RGB").resize((1, 1), Image.BOX).getpixel((0, 0))
    return {
        "width": image.width,
        "height": image.height,
        "format": image_format,
        "dominantColor": f"#{r:02x}{g:02x}{b:02x}",
    }
