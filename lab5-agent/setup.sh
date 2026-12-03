#!/usr/bin/env bash
# Install the tools the AgentCore CLI needs in SageMaker Code Editor.
# Idempotent: safe to run again. No credentials are read or written here.
#
# Usage:
#   bash setup.sh              install Node.js, uv, and the AgentCore CLI
#   bash setup.sh --bootstrap  also run cdk bootstrap for this account/region
#
# The setup and CDK bootstrap path were executed during the original GPU-path
# validation. Recheck the current CLI/template versions before an event.
set -euo pipefail

NODE_MIN_MAJOR=20

run_bootstrap=false
if [ "${1:-}" = "--bootstrap" ]; then
  run_bootstrap=true
fi

have_node_20() {
  command -v node >/dev/null 2>&1 || return 1
  local major
  major="$(node --version | sed 's/^v//' | cut -d. -f1)"
  [ "${major}" -ge "${NODE_MIN_MAJOR}" ]
}

echo "== Node.js (>= ${NODE_MIN_MAJOR}.12) =="
if have_node_20; then
  echo "Node.js already present: $(node --version)"
else
  echo "Installing Node.js into the conda base environment"
  if command -v conda >/dev/null 2>&1; then
    conda install -y -c conda-forge "nodejs>=20.12" || true
  fi
  if ! have_node_20; then
    echo "conda path did not give Node >= ${NODE_MIN_MAJOR}; falling back to nvm"
    export NVM_DIR="${HOME}/.nvm"
    if [ ! -s "${NVM_DIR}/nvm.sh" ]; then
      curl -fsSL https://raw.githubusercontent.com/nvm-sh/nvm/v0.40.1/install.sh | bash
    fi
    # shellcheck disable=SC1091
    . "${NVM_DIR}/nvm.sh"
    nvm install 20
    nvm use 20
  fi
fi

echo "== uv (for Python agent templates) =="
if command -v uv >/dev/null 2>&1; then
  echo "uv already present: $(uv --version)"
else
  pip install uv
fi

echo "== AgentCore CLI =="
if command -v agentcore >/dev/null 2>&1; then
  echo "agentcore already present: $(agentcore --version 2>/dev/null || echo unknown)"
else
  npm install -g @aws/agentcore
fi

echo "== Versions =="
node --version
agentcore --version || echo "agentcore --version not available"

echo "== CDK bootstrap =="
ACCOUNT_ID="$(aws sts get-caller-identity --query Account --output text)"
REGION="$(aws configure get region || echo "${AWS_REGION:-us-east-1}")"
BOOTSTRAP_CMD="npx --yes cdk bootstrap aws://${ACCOUNT_ID}/${REGION}"
if [ "${run_bootstrap}" = true ]; then
  echo "Running: ${BOOTSTRAP_CMD}"
  eval "${BOOTSTRAP_CMD}"
else
  echo "The account needs a CDK bootstrap once per Region before 'agentcore deploy'."
  echo "agentcore deploy bootstraps it for you, or run it yourself:"
  echo "  ${BOOTSTRAP_CMD}"
  echo "Re-run this script with --bootstrap to run it now."
fi

echo "Setup complete."
