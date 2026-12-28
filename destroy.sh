#!/usr/bin/env bash
# Usage: ./destroy.sh [region]
set -euo pipefail
export AWS_REGION=${1:-ap-south-1}
export AWS_PAGER=""
STACK=cloudfleet
ACC=$(aws sts get-caller-identity --query Account --output text)
BUCKET=cloudfleet-code-$ACC-$AWS_REGION

echo "This deletes stack '$STACK', its database and snapshots, and bucket $BUCKET"
echo "in account $ACC, region $AWS_REGION. It cannot be undone."
read -rp "Type DELETE to continue: " ANSWER
[[ $ANSWER == DELETE ]] || { echo "Cancelled."; exit 1; }

echo "Deleting the stack (this takes several minutes)..."
aws cloudformation delete-stack --stack-name "$STACK"
if ! aws cloudformation wait stack-delete-complete --stack-name "$STACK"; then
  aws cloudformation describe-stack-events --stack-name "$STACK" --output table \
    --query "StackEvents[?ResourceStatus=='DELETE_FAILED'].[LogicalResourceId,ResourceStatusReason]"
  exit 1
fi

echo "Deleting database snapshots..."
SNAPSHOTS=$(aws rds describe-db-snapshots --snapshot-type manual --output text \
  --query "DBSnapshots[?starts_with(DBInstanceIdentifier, '$STACK-db-')].DBSnapshotIdentifier")
for S in $SNAPSHOTS; do
  aws rds delete-db-snapshot --db-snapshot-identifier "$S" >/dev/null
done

echo "Deleting the code bucket..."
if aws s3api head-bucket --bucket "$BUCKET" >/dev/null 2>&1; then
  aws s3 rb "s3://$BUCKET" --force
fi
echo "Done."