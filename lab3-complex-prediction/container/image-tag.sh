#!/usr/bin/env bash
# Print the immutable image tag for the Boltz-2 container: "boltz2-" plus the
# 12-character SHA of the last commit that changed this directory.
# Set BOLTZ_IMAGE_TAG to override, for example when building outside a git checkout.
set -euo pipefail

cd "$(dirname "$0")"

if [ -n "${BOLTZ_IMAGE_TAG:-}" ]; then
    echo "${BOLTZ_IMAGE_TAG}"
    exit 0
fi

if ! git rev-parse --is-inside-work-tree >/dev/null 2>&1; then
    echo "Not inside a git checkout. Set BOLTZ_IMAGE_TAG to an immutable tag." >&2
    exit 1
fi
if [ -n "$(git status --porcelain --untracked-files=normal -- .)" ]; then
    echo "Uncommitted changes under lab3-complex-prediction/container. Commit them or set BOLTZ_IMAGE_TAG." >&2
    exit 1
fi
SHA="$(git log -1 --format=%H -- . | cut -c1-12)"
if [ -z "${SHA}" ]; then
    echo "No commit found for this directory. Set BOLTZ_IMAGE_TAG." >&2
    exit 1
fi
echo "boltz2-${SHA}"
