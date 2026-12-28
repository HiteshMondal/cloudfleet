#!/usr/bin/env bash
# Usage: ./deploy.sh <your-public-ip>/32 [region]
set -euo pipefail
CIDR=${1:?Usage: ./deploy.sh <your-public-ip>/32 [region]}
export AWS_REGION=${2:-ap-south-1}
cd "$(dirname "$0")"
ACC=$(aws sts get-caller-identity --query Account --output text)
BUCKET=cloudfleet-code-$ACC-$AWS_REGION
aws s3api head-bucket --bucket "$BUCKET" 2>/dev/null || aws s3 mb "s3://$BUCKET"
KEY=app-$(date +%s).zip
zip -qr "/tmp/$KEY" backend frontend
aws s3 cp "/tmp/$KEY" "s3://$BUCKET/$KEY"
aws cloudformation deploy --stack-name cloudfleet --template-file infra/template.yaml \
  --capabilities CAPABILITY_IAM \
  --parameter-overrides CodeBucket="$BUCKET" CodeKey="$KEY" AllowedCidr="$CIDR"
aws cloudformation describe-stacks --stack-name cloudfleet --query "Stacks[0].Outputs[0].OutputValue" --output text
