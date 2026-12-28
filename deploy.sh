#!/bin/sh
# Usage: sh deploy.sh [your-public-ip/32] [region]
set -eu
cd "$(dirname "$0")"
die() { echo "$1" >&2; exit 1; }
command -v aws >/dev/null 2>&1 || die "Install AWS CLI v2, then run: aws configure"

CIDR=${1:-}
if [ -z "$CIDR" ]; then
  [ "${AWS_EXECUTION_ENV:-}" != CloudShell ] || die "In CloudShell, pass your computer's IP: sh deploy.sh <ip>/32"
  URL=https://checkip.amazonaws.com
  IP=$( (curl -fsS "$URL" || wget -qO- "$URL") 2>/dev/null) || IP=
  [ -n "$IP" ] || die "Could not detect your IP. Run: sh deploy.sh <ip>/32"
  CIDR=$IP/32
  echo "Allowing dashboard access from $CIDR"
fi
export AWS_REGION="${2:-ap-south-1}"
export AWS_PAGER=""

ACC=$(aws sts get-caller-identity --query Account --output text)
TOKEN=${ADMIN_TOKEN:-$(od -An -N16 -tx1 /dev/urandom | tr -d ' \n')}
BUCKET=cloudfleet-code-$ACC-$AWS_REGION
KEY=app-$(date +%s).zip
TMP=$(mktemp -d); trap 'rm -rf "$TMP"' EXIT
if command -v zip >/dev/null 2>&1; then zip -qr "$TMP/$KEY" backend frontend
elif command -v python3 >/dev/null 2>&1; then python3 -m zipfile -c "$TMP/$KEY" backend frontend
else die "Install zip or python3, then run again."
fi

aws s3api head-bucket --bucket "$BUCKET" >/dev/null 2>&1 || aws s3 mb "s3://$BUCKET"
aws s3 cp "$TMP/$KEY" "s3://$BUCKET/$KEY"
aws cloudformation deploy --stack-name cloudfleet --template-file infra/template.yaml \
  --capabilities CAPABILITY_IAM \
  --parameter-overrides CodeBucket="$BUCKET" CodeKey="$KEY" AllowedCidr="$CIDR" AdminToken="$TOKEN"
aws cloudformation describe-stacks --stack-name cloudfleet --query "Stacks[0].Outputs[0].OutputValue" --output text

echo "Admin token: $TOKEN"
