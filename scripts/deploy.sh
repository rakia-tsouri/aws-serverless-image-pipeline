#!/usr/bin/env bash
# One-command deploy: layer -> CloudFormation (SAM) -> frontend upload -> CloudFront invalidation.
# Usage: STACK_NAME=image-pipeline AWS_REGION=us-east-1 ./scripts/deploy.sh [you@example.com]
set -euo pipefail
cd "$(dirname "$0")/.."

STACK="${STACK_NAME:-image-pipeline}"   # lowercase letters, digits and hyphens only (used in bucket names)
REGION="${AWS_REGION:-us-east-1}"
EMAIL="${1:-}"

./scripts/build_layer.sh

sam deploy \
  --template-file template.yaml \
  --stack-name "$STACK" --region "$REGION" \
  --capabilities CAPABILITY_IAM \
  --resolve-s3 --no-confirm-changeset --no-fail-on-empty-changeset \
  --parameter-overrides "NotificationEmail=${EMAIL}"

out() { aws cloudformation describe-stacks --stack-name "$STACK" --region "$REGION" \
  --query "Stacks[0].Outputs[?OutputKey=='$1'].OutputValue" --output text; }

FRONTEND_BUCKET="$(out FrontendBucketName)"
DISTRIBUTION_ID="$(out DistributionId)"

aws s3 sync source/frontend "s3://${FRONTEND_BUCKET}" --delete --region "$REGION"
aws cloudfront create-invalidation --distribution-id "$DISTRIBUTION_ID" --paths "/*" >/dev/null

echo
echo "Deployed. Open: $(out SiteUrl)"
[ -n "$EMAIL" ] && echo "Confirm the SNS subscription email sent to $EMAIL to receive notifications."
