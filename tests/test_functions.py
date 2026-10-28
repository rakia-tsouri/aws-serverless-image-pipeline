"""Unit tests for the Lambda functions (S3 and DynamoDB are mocked with moto)."""
import importlib.util
import io
import json
import os
import pathlib

import boto3
import pytest
from moto import mock_aws
from PIL import Image

ROOT = pathlib.Path(__file__).resolve().parent.parent / "source" / "functions"
REGION = "us-east-1"


@pytest.fixture(autouse=True)
def aws_env(monkeypatch):
    for key, value in {
        "AWS_ACCESS_KEY_ID": "test", "AWS_SECRET_ACCESS_KEY": "test", "AWS_SESSION_TOKEN": "test",
        "AWS_REGION": REGION, "AWS_DEFAULT_REGION": REGION,
        "TABLE_NAME": "images", "SOURCE_BUCKET": "src", "PROCESSED_BUCKET": "dst",
        "MAX_UPLOAD_MB": "1", "WATERMARK_TEXT": "Test mark",
    }.items():
        monkeypatch.setenv(key, value)


def load(name):
    spec = importlib.util.spec_from_file_location(f"{name}_app", ROOT / name / "app.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def png_bytes(size=(800, 600), color=(200, 40, 40)):
    buf = io.BytesIO()
    Image.new("RGB", size, color).save(buf, "PNG")
    return buf.getvalue()


@pytest.fixture
def buckets():
    with mock_aws():
        s3 = boto3.client("s3", region_name=REGION)
        s3.create_bucket(Bucket="src")
        s3.create_bucket(Bucket="dst")
        yield s3


def put(s3, key, body, content_type="image/png"):
    s3.put_object(Bucket="src", Key=key, Body=body, ContentType=content_type)


def test_validate_accepts_png(buckets):
    put(buckets, "uploads/abc/a.png", png_bytes())
    out = load("validate").handler({"imageId": "abc", "bucket": "src", "key": "uploads/abc/a.png"}, None)
    assert (out["width"], out["height"], out["format"]) == (800, 600, "PNG")


def test_validate_rejects_non_image(buckets):
    put(buckets, "uploads/abc/a.png", b"not an image")
    module = load("validate")
    with pytest.raises(module.InvalidImageError):
        module.handler({"imageId": "abc", "bucket": "src", "key": "uploads/abc/a.png"}, None)


def test_validate_rejects_wrong_content_type(buckets):
    put(buckets, "uploads/abc/a.png", png_bytes(), "text/plain")
    module = load("validate")
    with pytest.raises(module.InvalidImageError):
        module.handler({"imageId": "abc", "bucket": "src", "key": "uploads/abc/a.png"}, None)


def test_process_thumbnail_and_web(buckets):
    put(buckets, "uploads/abc/a.png", png_bytes((2000, 1000)))
    module = load("process")
    base = {"imageId": "abc", "bucket": "src", "key": "uploads/abc/a.png"}

    thumb = module.handler({**base, "variant": "thumbnail"}, None)
    web = module.handler({**base, "variant": "web"}, None)

    assert thumb["key"] == "thumbs/abc.webp" and max(thumb["width"], thumb["height"]) == 320
    assert web["key"] == "web/abc.webp" and max(web["width"], web["height"]) == 1280
    stored = Image.open(io.BytesIO(buckets.get_object(Bucket="dst", Key="web/abc.webp")["Body"].read()))
    assert stored.format == "WEBP"
    # the watermark must change pixels in the bottom-right corner of an otherwise flat image
    corner = stored.convert("RGB").crop((stored.width - 200, stored.height - 40, stored.width, stored.height))
    assert any(low != high for low, high in corner.getextrema())


def test_metadata(buckets):
    put(buckets, "uploads/abc/a.png", png_bytes((300, 200), (255, 0, 0)))
    out = load("metadata").handler({"imageId": "abc", "bucket": "src", "key": "uploads/abc/a.png"}, None)
    assert out["width"] == 300 and out["height"] == 200 and out["dominantColor"] == "#ff0000"


def test_presign_creates_record_and_rejects_bad_type(buckets):
    ddb = boto3.resource("dynamodb", region_name=REGION)
    ddb.create_table(
        TableName="images", BillingMode="PAY_PER_REQUEST",
        AttributeDefinitions=[{"AttributeName": "imageId", "AttributeType": "S"}],
        KeySchema=[{"AttributeName": "imageId", "KeyType": "HASH"}],
    )
    module = load("presign")

    ok = module.handler({"body": json.dumps({"filename": "My Photo!.png", "contentType": "image/png"})}, None)
    body = json.loads(ok["body"])
    assert ok["statusCode"] == 201
    assert body["upload"]["fields"]["key"] == f"uploads/{body['imageId']}/My_Photo_.png"
    assert ddb.Table("images").get_item(Key={"imageId": body["imageId"]})["Item"]["status"] == "UPLOADING"

    bad = module.handler({"body": json.dumps({"filename": "x.exe", "contentType": "application/octet-stream"})}, None)
    assert bad["statusCode"] == 400
