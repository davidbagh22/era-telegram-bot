#!/usr/bin/env bash
# Regenerate requirements-lock.txt (exact pins for Docker/CI) from requirements.txt.
# Usage: bash scripts/update_requirements_lock.sh   (needs `uv`: pip install uv)
set -euo pipefail
cd "$(dirname "$0")/.."
uv pip compile requirements.txt \
  --python-version 3.12 \
  --python-platform x86_64-manylinux_2_28 \
  --no-header \
  -o requirements-lock.txt
