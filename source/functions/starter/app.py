"""SQS consumer - starts one Step Functions execution per uploaded image.

S3 -> SQS -> this Lambda. SQS absorbs bursts and retries; messages that keep failing
move to the dead-letter queue after 3 receives (see template.yaml).
"""
import json
import logging
import os
from urllib.parse import unquote_plus

import boto3
from botocore.exceptions import ClientError

logger = logging.getLogger()
logger.setLevel(logging.INFO)

sfn = boto3.client("stepfunctions")
table = boto3.resource("dynamodb").Table(os.environ["TABLE_NAME"])
STATE_MACHINE_ARN = os.environ["STATE_MACHINE_ARN"]


def _start(bucket, key, size):
    parts = key.split("/")
    if len(parts) < 3 or parts[0] != "uploads":
        logger.warning("Ignoring unexpected key %s", key)
        return
    image_id = parts[1]

    try:
        table.update_item(
            Key={"imageId": image_id},
            UpdateExpression="SET #s = :p",
            ConditionExpression="attribute_exists(imageId)",
            ExpressionAttributeNames={"#s": "status"},
            ExpressionAttributeValues={":p": "PROCESSING"},
        )
    except ClientError as exc:
        if exc.response["Error"]["Code"] == "ConditionalCheckFailedException":
            logger.warning("No record for image %s (expired?) - skipping", image_id)
            return
        raise

    try:
        # Execution name = imageId -> duplicate S3 events cannot start the workflow twice.
        sfn.start_execution(
            stateMachineArn=STATE_MACHINE_ARN,
            name=image_id,
            input=json.dumps({"imageId": image_id, "bucket": bucket, "key": key, "size": size}),
        )
        logger.info("Started workflow for %s", image_id)
    except sfn.exceptions.ExecutionAlreadyExists:
        logger.info("Workflow for %s already started - duplicate event", image_id)


def handler(event, context):
    failures = []
    for record in event["Records"]:
        try:
            body = json.loads(record["body"])
            for s3_event in body.get("Records", []):  # S3 test events have no Records
                _start(
                    s3_event["s3"]["bucket"]["name"],
                    unquote_plus(s3_event["s3"]["object"]["key"]),
                    s3_event["s3"]["object"].get("size", 0),
                )
        except Exception:
            logger.exception("Failed to handle message %s", record["messageId"])
            failures.append({"itemIdentifier": record["messageId"]})
    return {"batchItemFailures": failures}  # only failed messages return to the queue
