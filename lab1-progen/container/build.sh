#!/usr/bin/env bash
# Build the pinned ProGen2 CPU image and push it to a private ECR repository.
set -euo pipefail

AWS_REGION="${AWS_REGION:-$(aws configure get region)}"
AWS_REGION="${AWS_REGION:-us-east-1}"
AWS_ACCOUNT_ID="$(aws sts get-caller-identity --query Account --output text)"
DLC_REGION="us-east-1"
SAGEMAKER_ACCOUNT_ID="763104351884"
IMAGE_NAME="models/progen2"
IMAGE_TAG="progen2-small-43237a0"
ECR_URI="${AWS_ACCOUNT_ID}.dkr.ecr.${AWS_REGION}.amazonaws.com/${IMAGE_NAME}:${IMAGE_TAG}"

echo "Authenticating with the pinned SageMaker DLC registry in ${DLC_REGION}..."
aws ecr get-login-password --region "$DLC_REGION" \
  | docker login --username AWS --password-stdin "${SAGEMAKER_ACCOUNT_ID}.dkr.ecr.${DLC_REGION}.amazonaws.com"

echo "Authenticating with your ECR registry in ${AWS_REGION}..."
aws ecr get-login-password --region "$AWS_REGION" \
  | docker login --username AWS --password-stdin "${AWS_ACCOUNT_ID}.dkr.ecr.${AWS_REGION}.amazonaws.com"

echo "Creating the ECR repository if it does not exist..."
aws ecr describe-repositories --repository-names "$IMAGE_NAME" --region "$AWS_REGION" --no-cli-pager 2>/dev/null \
  || aws ecr create-repository --repository-name "$IMAGE_NAME" --region "$AWS_REGION" --no-cli-pager

NET_ARGS=()
if docker network inspect sagemaker >/dev/null 2>&1; then
  NET_ARGS=(--network sagemaker)
fi

echo "Building the pinned ProGen2 CPU image..."
docker build "${NET_ARGS[@]}" -t "${IMAGE_NAME}:${IMAGE_TAG}" .

echo "Tagging and pushing ${ECR_URI}..."
docker tag "${IMAGE_NAME}:${IMAGE_TAG}" "$ECR_URI"
docker push "$ECR_URI"

echo "Pushed: ${ECR_URI}"
