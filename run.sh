#!/usr/bin/env bash
# Exit immediately if a command exits with a non-zero status
set -e

echo "==> Installing uv..."
curl -LsSf https://astral.sh/uv/install.sh | sh

# Ensure uv is available in PATH for this build session
export PATH="$HOME/.local/bin:$PATH"

echo "==> Installing dependencies with uv..."
# Installs dependencies directly into the system/environment Vercel uses
uv pip install --system -r requirements.txt

echo "==> Build complete!"