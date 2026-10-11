"""Workflow step 2 - resize (and optionally watermark) one variant of the image."""
import io
import os

import boto3
from PIL import Image, ImageDraw, ImageFont, ImageOps

s3 = boto3.client("s3")
PROCESSED_BUCKET = os.environ["PROCESSED_BUCKET"]
WATERMARK_TEXT = os.environ.get("WATERMARK_TEXT", "Serverless Image Pipeline")

VARIANTS = {
    "thumbnail": {"max_side": 320, "prefix": "thumbs", "watermark": False, "quality": 80},
    "web": {"max_side": 1280, "prefix": "web", "watermark": True, "quality": 85},
}


def add_watermark(image, text):
    """Stamp semi-transparent text in the bottom-right corner."""
    image = image.convert("RGBA")
    overlay = Image.new("RGBA", image.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    font_size = max(14, image.width // 28)
    font = ImageFont.load_default(size=font_size)
    left, top, right, bottom = draw.textbbox((0, 0), text, font=font)
    margin = font_size // 2
    x = max(margin, image.width - (right - left) - margin)
    y = max(margin, image.height - (bottom - top) - margin)
    draw.text((x + 2, y + 2), text, font=font, fill=(0, 0, 0, 110))  # soft shadow
    draw.text((x, y), text, font=font, fill=(255, 255, 255, 210))
    return Image.alpha_composite(image, overlay)


def handler(event, context):
    config = VARIANTS[event["variant"]]
    body = s3.get_object(Bucket=event["bucket"], Key=event["key"])["Body"].read()

    with Image.open(io.BytesIO(body)) as source:
        image = ImageOps.exif_transpose(source)  # honour camera rotation
    image.thumbnail((config["max_side"], config["max_side"]), Image.LANCZOS)

    if image.mode not in ("RGB", "RGBA"):
        image = image.convert("RGB")
    if config["watermark"]:
        image = add_watermark(image, WATERMARK_TEXT)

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
