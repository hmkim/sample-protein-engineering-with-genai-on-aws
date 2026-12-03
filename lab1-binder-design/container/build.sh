#!/usr/bin/env bash
# Build the RFdiffusion + ProteinMPNN image and push it to a private ECR repo.
# Region-agnostic: resolves the account and region at run time.
set -euo pipefail

cd "$(dirname "$0")"

AWS_REGION="${AWS_REGION:-$(aws configure get region)}"
AWS_REGION="${AWS_REGION:-us-east-1}"
AWS_ACCOUNT_ID="$(aws sts get-caller-identity --query Account --output text)"
IMAGE_NAME="models/binder-design"
IMAGE_TAG="latest"
ECR_URI="${AWS_ACCOUNT_ID}.dkr.ecr.${AWS_REGION}.amazonaws.com/${IMAGE_NAME}:${IMAGE_TAG}"

echo "Authenticating with your ECR in ${AWS_REGION}..."
aws ecr get-login-password --region "$AWS_REGION" \
  | docker login --username AWS --password-stdin "${AWS_ACCOUNT_ID}.dkr.ecr.${AWS_REGION}.amazonaws.com"

echo "Creating ECR repository if it does not exist..."
aws ecr describe-repositories --repository-names "$IMAGE_NAME" --region "$AWS_REGION" --no-cli-pager 2>/dev/null \
  || aws ecr create-repository --repository-name "$IMAGE_NAME" --region "$AWS_REGION" --no-cli-pager

echo "Building image (GPU base, downloads RFdiffusion weights)..."
if [[ "${DOCKER_HOST:-}" == "unix:///docker/proxy.sock" ]]; then
  # SageMaker Studio supports Docker API 1.41 and requires this build network.
  DOCKER_API_VERSION="${DOCKER_API_VERSION:-1.41}" DOCKER_BUILDKIT=0 \
    docker build --network sagemaker -t "${IMAGE_NAME}:${IMAGE_TAG}" .
else
  docker build -t "${IMAGE_NAME}:${IMAGE_TAG}" .
fi

echo "Tagging and pushing to ${ECR_URI}..."
docker tag "${IMAGE_NAME}:${IMAGE_TAG}" "$ECR_URI"
docker push "$ECR_URI"

echo "Pushed: ${ECR_URI}"
