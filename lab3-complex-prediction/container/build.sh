#!/usr/bin/env bash
# Build the Boltz-2 container image and push it to a private Amazon ECR repository
# that AWS HealthOmics can pull from.
set -euo pipefail

cd "$(dirname "$0")"

AWS_REGION="${AWS_REGION:-$(aws configure get region)}"
if [ -z "${AWS_REGION}" ]; then
    echo "AWS_REGION is not set and no default region is configured." >&2
    exit 1
fi
AWS_ACCOUNT_ID=$(aws sts get-caller-identity --query Account --output text)
IMAGE_NAME="boltz2"
IMAGE_TAG="$(./image-tag.sh)"
REGISTRY="${AWS_ACCOUNT_ID}.dkr.ecr.${AWS_REGION}.amazonaws.com"
ECR_URI="${REGISTRY}/${IMAGE_NAME}:${IMAGE_TAG}"

echo "Region: ${AWS_REGION}"
echo "Image tag: ${IMAGE_TAG}"

echo "Creating ECR repository if it does not exist..."
aws ecr describe-repositories --repository-names "${IMAGE_NAME}" --region "${AWS_REGION}" --no-cli-pager >/dev/null 2>&1 || \
    aws ecr create-repository --repository-name "${IMAGE_NAME}" --image-tag-mutability IMMUTABLE --region "${AWS_REGION}" --no-cli-pager

# create-repository does not change a repository that already exists. Enforce
# immutability explicitly so a versioned tag cannot be overwritten on reruns.
aws ecr put-image-tag-mutability \
    --repository-name "${IMAGE_NAME}" \
    --image-tag-mutability IMMUTABLE \
    --region "${AWS_REGION}" \
    --no-cli-pager >/dev/null

echo "Allowing AWS HealthOmics to pull from the repository..."
aws ecr set-repository-policy \
    --repository-name "${IMAGE_NAME}" \
    --policy-text file://omics-ecr-repo-policy.json \
    --region "${AWS_REGION}" \
    --no-cli-pager

if aws ecr describe-images --repository-name "${IMAGE_NAME}" --image-ids imageTag="${IMAGE_TAG}" \
    --region "${AWS_REGION}" --no-cli-pager >/dev/null 2>&1; then
    echo "Image ${ECR_URI} already exists. Tags are immutable, so nothing to build."
    exit 0
fi

echo "Building Docker image..."
if [[ "${DOCKER_HOST:-}" == "unix:///docker/proxy.sock" ]]; then
    # SageMaker Studio supports Docker API 1.41 and requires this build network.
    DOCKER_API_VERSION=1.41 DOCKER_BUILDKIT=0 \
        docker build --network sagemaker -t "${IMAGE_NAME}:${IMAGE_TAG}" .
else
    docker build -t "${IMAGE_NAME}:${IMAGE_TAG}" .
fi

echo "Tagging image for ECR: ${ECR_URI}"
docker tag "${IMAGE_NAME}:${IMAGE_TAG}" "${ECR_URI}"

echo "Logging in to ${REGISTRY} ..."
aws ecr get-login-password --region "${AWS_REGION}" | docker login --username AWS --password-stdin "${REGISTRY}"

echo "Pushing image to ECR..."
docker image push "${ECR_URI}"

echo "Successfully built and pushed image: ${ECR_URI}"
