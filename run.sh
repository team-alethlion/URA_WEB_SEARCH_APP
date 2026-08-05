#!/usr/bin/env bash
# Exit immediately if a command exits with a non-zero status
set -e

echo "==> Syncing dependencies with uv..."
uv sync --frozen

echo "==> Build complete!"