#!/usr/bin/env bash
# Empties the three buckets and deletes the stack. Usage: STACK_NAME=image-pipeline ./scripts/destroy.sh
set -euo pipefail
STACK="${STACK_NAME:-image-pipeline}"
REGION="${AWS_REGION:-us-east-1}"

out() { aws cloudformation describe-stacks --stack-name "$STACK" --region "$REGION" \
  --query "Stacks[0].Outputs[?OutputKey=='$1'].OutputValue" --output text; }

for key in SourceBucketName ProcessedBucketName FrontendBucketName; do
  bucket="$(out "$key")"
  echo "Emptying s3://$bucket"
  aws s3 rm "s3://$bucket" --recursive --region "$REGION" >/dev/null
done

aws cloudformation delete-stack --stack-name "$STACK" --region "$REGION"
echo "Waiting for the stack to be deleted (CloudFront can take a few minutes)..."
aws cloudformation wait stack-delete-complete --stack-name "$STACK" --region "$REGION"
echo "Stack deleted."
