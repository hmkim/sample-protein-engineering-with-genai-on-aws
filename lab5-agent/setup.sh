#!/usr/bin/env bash
# Install the tools the AgentCore CLI needs in SageMaker Code Editor.
# Idempotent: safe to run again. No credentials are read or written here.
#
# Usage:
#   bash setup.sh              install Node.js, uv, and the AgentCore CLI
#   bash setup.sh --bootstrap  also run cdk bootstrap for this account/region
#
# Requires Node.js 22 or later and pins the AgentCore CLI to the validated
# version. Recheck both before moving to a newer CLI release.
set -euo pipefail

NODE_MIN_MAJOR=22
AGENTCORE_CLI_VERSION="1.6.0"

run_bootstrap=false
if [ "${1:-}" = "--bootstrap" ]; then
  run_bootstrap=true
fi

have_node_min() {
  command -v node >/dev/null 2>&1 || return 1
  local major
  major="$(node --version | sed 's/^v//' | cut -d. -f1)"
  [ "${major}" -ge "${NODE_MIN_MAJOR}" ]
}

echo "== Node.js (>= ${NODE_MIN_MAJOR}) =="
if have_node_min; then
  echo "Node.js already present: $(node --version)"
else
  echo "Installing Node.js into the conda base environment"
  if command -v conda >/dev/null 2>&1; then
    conda install -y -c conda-forge "nodejs>=${NODE_MIN_MAJOR}" || true
  fi
  if ! have_node_min; then
    echo "conda path did not give Node >= ${NODE_MIN_MAJOR}; falling back to nvm"
    export NVM_DIR="${HOME}/.nvm"
    if [ ! -s "${NVM_DIR}/nvm.sh" ]; then
      curl -fsSL https://raw.githubusercontent.com/nvm-sh/nvm/v0.40.1/install.sh | bash
    fi
    # shellcheck disable=SC1091
    . "${NVM_DIR}/nvm.sh"
    nvm install "${NODE_MIN_MAJOR}"
    nvm use "${NODE_MIN_MAJOR}"
  fi
fi

echo "== uv (for Python agent templates) =="
if command -v uv >/dev/null 2>&1; then
  echo "uv already present: $(uv --version)"
else
  pip install uv
fi

echo "== AgentCore CLI ${AGENTCORE_CLI_VERSION} =="
installed_cli="$(agentcore --version 2>/dev/null | grep -Eo '[0-9]+\.[0-9]+\.[0-9]+' | head -n 1 || true)"
if [ "${installed_cli}" = "${AGENTCORE_CLI_VERSION}" ]; then
  echo "agentcore ${installed_cli} already present"
else
  echo "Installing @aws/agentcore@${AGENTCORE_CLI_VERSION} (found: ${installed_cli:-none})"
  npm install -g "@aws/agentcore@${AGENTCORE_CLI_VERSION}"
fi

echo "== Versions =="
node --version
agentcore --version || echo "agentcore --version not available"
if [ "$(agentcore --version 2>/dev/null | grep -Eo '[0-9]+\.[0-9]+\.[0-9]+' | head -n 1)" != "${AGENTCORE_CLI_VERSION}" ]; then
  echo "Expected AgentCore CLI ${AGENTCORE_CLI_VERSION}." >&2
  exit 1
fi

echo "== CDK bootstrap =="
ACCOUNT_ID="$(aws sts get-caller-identity --query Account --output text)"
REGION="${AWS_REGION:-$(aws configure get region)}"
REGION="${REGION:-us-east-1}"
BOOTSTRAP_TARGET="aws://${ACCOUNT_ID}/${REGION}"
if [ "${run_bootstrap}" = true ]; then
  echo "Running: npx --yes cdk bootstrap ${BOOTSTRAP_TARGET}"
  npx --yes cdk bootstrap "${BOOTSTRAP_TARGET}"
else
  echo "The account needs a CDK bootstrap once per Region before 'agentcore deploy'."
  echo "agentcore deploy bootstraps it for you, or run it yourself:"
  echo "  npx --yes cdk bootstrap ${BOOTSTRAP_TARGET}"
  echo "Re-run this script with --bootstrap to run it now."
fi

echo "Setup complete."
