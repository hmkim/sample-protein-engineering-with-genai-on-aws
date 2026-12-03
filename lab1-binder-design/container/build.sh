#!/usr/bin/env bash
# Build the RFdiffusion + ProteinMPNN image and push it to a private ECR repo.
# Region-agnostic: resolves the account and region at run time.
set -euo pipefail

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

# SageMaker Code Editor needs the "sagemaker" Docker network; other hosts (CodeBuild, EC2) do not have it.
NET_ARGS=()
if docker network inspect sagemaker >/dev/null 2>&1; then NET_ARGS=(--network sagemaker); fi

echo "Building image (GPU base, downloads RFdiffusion weights)..."
docker build "${NET_ARGS[@]}" --build-arg AWS_REGION="$AWS_REGION" -t "${IMAGE_NAME}:${IMAGE_TAG}" .

echo "Tagging and pushing to ${ECR_URI}..."
docker tag "${IMAGE_NAME}:${IMAGE_TAG}" "$ECR_URI"
docker push "$ECR_URI"

echo "Pushed: ${ECR_URI}"
