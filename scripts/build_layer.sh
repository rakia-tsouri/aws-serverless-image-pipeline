#!/usr/bin/env bash
# Builds the Pillow Lambda layer for Linux x86_64 / Python 3.12, whatever your OS is.
set -euo pipefail
cd "$(dirname "$0")/.."

TARGET=source/layers/pillow/python
rm -rf "$TARGET"
pip install --quiet --target "$TARGET" \
  --platform manylinux2014_x86_64 --platform manylinux_2_28_x86_64 \
  --implementation cp --python-version 3.12 --only-binary=:all: \
  -r source/layers/pillow/requirements.txt
find "$TARGET" -name "__pycache__" -type d -prune -exec rm -rf {} +
echo "Layer built in $TARGET ($(du -sh "$TARGET" | cut -f1))"
