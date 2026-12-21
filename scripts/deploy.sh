#!/usr/bin/env bash
# Build, push and roll out one image tag; then wait for the service and smoke-test the live URL.
#   scripts/deploy.sh            -> build and deploy the current commit (tag = short git SHA)
#   scripts/deploy.sh <tag>      -> roll back / forward to an image tag already in ECR (no build)
# Needs: AWS credentials in your shell, Docker running, infra/terraform.tfvars with alarm_email (gitignored).
set -euo pipefail
cd "$(dirname "$0")/.."

TAG="${1:-}"
REPO_URL="$(terraform -chdir=infra output -raw ecr_repository_url)"
REGION="$(terraform -chdir=infra output -raw ecr_repository_url | cut -d. -f4)"
CLUSTER="$(terraform -chdir=infra output -raw cluster)"
SERVICE="$(terraform -chdir=infra output -raw service)"

if [[ -z "$TAG" ]]; then
  if [[ -n "$(git status --porcelain)" ]]; then
    echo "Commit your changes first: the image tag is the git SHA." >&2
    exit 1
  fi
  TAG="$(git rev-parse --short=12 HEAD)"
  aws ecr get-login-password --region "$REGION" | docker login --username AWS --password-stdin "${REPO_URL%%/*}"
  docker build --platform linux/arm64 -t "$REPO_URL:$TAG" .
  docker push "$REPO_URL:$TAG"
else
  aws ecr describe-images --region "$REGION" --repository-name "${REPO_URL##*/}" --image-ids imageTag="$TAG" >/dev/null
fi

terraform -chdir=infra apply -auto-approve -input=false -var "image_tag=$TAG"
echo "Waiting for $SERVICE to be stable..."
aws ecs wait services-stable --region "$REGION" --cluster "$CLUSTER" --services "$SERVICE"
URL="$(terraform -chdir=infra output -raw url)"
backend/.venv/bin/python scripts/smoke_live.py "$URL"
echo "Deployed $TAG to $URL"
