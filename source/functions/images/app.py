"""GET /api/images and GET /api/images/{imageId} - read image records from DynamoDB."""
import json
import os
from decimal import Decimal

import boto3
from boto3.dynamodb.conditions import Key

table = boto3.resource("dynamodb").Table(os.environ["TABLE_NAME"])
PAGE_SIZE = 24


def _json_default(value):
    if isinstance(value, Decimal):
        return int(value) if value == value.to_integral_value() else float(value)
    raise TypeError(f"Cannot serialise {type(value)}")


def _response(status, body):
    return {
        "statusCode": status,
        "headers": {"Content-Type": "application/json"},
        "body": json.dumps(body, default=_json_default),
    }


def _public(item):
    """Shape a DynamoDB item for the browser. Image URLs are same-origin CloudFront paths."""
    out = {
        "imageId": item["imageId"],
        "filename": item.get("filename"),
        "status": item["status"],
        "createdAt": item.get("createdAt"),
    }
    if item["status"] == "DONE":
        out.update(
            {
                "width": item.get("imgWidth"),
                "height": item.get("imgHeight"),
                "format": item.get("imgFormat"),
                "sizeBytes": item.get("sizeBytes"),
                "dominantColor": item.get("dominantColor"),
                "thumbUrl": f"/{item['thumbnailKey']}",
                "webUrl": f"/{item['webKey']}",
            }
        )
    if item["status"] == "FAILED":
        out["error"] = item.get("errorMessage", "Processing failed.")
    return out


def handler(event, context):
    image_id = (event.get("pathParameters") or {}).get("imageId")

    if image_id:
        item = table.get_item(Key={"imageId": image_id}).get("Item")
        if not item:
            return _response(404, {"message": "Image not found."})
        return _response(200, _public(item))

    result = table.query(
        IndexName="StatusIndex",
        KeyConditionExpression=Key("status").eq("DONE"),
        ScanIndexForward=False,  # newest first
        Limit=PAGE_SIZE,
    )
    return _response(200, {"images": [_public(i) for i in result["Items"]]})
