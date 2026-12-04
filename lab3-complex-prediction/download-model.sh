#!/usr/bin/env bash
# Download the reviewed Boltz-2 model snapshot in an isolated Python environment.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"

MODEL_REPO="boltz-community/boltz-2"
MODEL_REVISION="6fdef46d763fee7fbb83ca5501ccceff43b85607"
HF_HUB_VERSION="1.8.0"
PYTHON_BIN="${PYTHON_BIN:-python}"
VENV_DIR="${BOLTZ_HF_VENV:-${HOME}/.cache/protein-workshop/huggingface-hub-${HF_HUB_VERSION}}"
MODEL_DIR="${BOLTZ_MODEL_DIR:-${REPO_ROOT}/data/lab3-complex/model}"

mkdir -p "$(dirname "${VENV_DIR}")" "${MODEL_DIR}"
if [ ! -x "${VENV_DIR}/bin/hf" ]; then
    "${PYTHON_BIN}" -m venv "${VENV_DIR}"
    "${VENV_DIR}/bin/python" -m pip install --disable-pip-version-check \
        "huggingface_hub==${HF_HUB_VERSION}"
fi

echo "Downloading ${MODEL_REPO} revision ${MODEL_REVISION}"
"${VENV_DIR}/bin/hf" download "${MODEL_REPO}" \
    --revision "${MODEL_REVISION}" \
    --local-dir "${MODEL_DIR}"
echo "Boltz-2 model files: ${MODEL_DIR}"
