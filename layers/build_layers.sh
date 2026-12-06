#!/usr/bin/env bash
# Builds the two AWS Lambda layers used by this project (Python 3.12, x86_64):
#   openai-layer.zip -> the "openai" library (used by chat-openai)
#   pdf-layer.zip    -> fpdf2 + uharfbuzz + DejaVu fonts (used by chat-export for PDF files)
#
# Run it on Linux, macOS, WSL or AWS CloudShell:
#   chmod +x build_layers.sh && ./build_layers.sh
#
# Then upload each zip in: Lambda -> Layers -> Create layer
#   (Compatible runtime: Python 3.12, Architecture: x86_64)

set -euo pipefail

PY_VERSION="3.12"
PLATFORM="manylinux2014_x86_64"
FONTS_URL="https://github.com/dejavu-fonts/dejavu-fonts/releases/download/version_2_37/dejavu-fonts-ttf-2.37.zip"

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
BUILD_DIR="$SCRIPT_DIR/build"
rm -rf "$BUILD_DIR"
mkdir -p "$BUILD_DIR"

install_packages() {
  # $1 = target folder, rest = packages
  local target="$1"; shift
  python3 -m pip install --quiet \
    --platform "$PLATFORM" \
    --implementation cp \
    --python-version "$PY_VERSION" \
    --only-binary=:all: \
    --target "$target" \
    "$@"
}

echo "==> Building openai-layer.zip"
mkdir -p "$BUILD_DIR/openai/python"
install_packages "$BUILD_DIR/openai/python" -r "$SCRIPT_DIR/openai-requirements.txt"
(cd "$BUILD_DIR/openai" && zip -qr9 "$SCRIPT_DIR/openai-layer.zip" python)

echo "==> Building pdf-layer.zip"
mkdir -p "$BUILD_DIR/pdf/python" "$BUILD_DIR/pdf/fonts"
install_packages "$BUILD_DIR/pdf/python" -r "$SCRIPT_DIR/pdf-requirements.txt"
curl -sSL -o "$BUILD_DIR/fonts.zip" "$FONTS_URL"
unzip -qj "$BUILD_DIR/fonts.zip" "*/ttf/DejaVuSans.ttf" "*/ttf/DejaVuSans-Bold.ttf" -d "$BUILD_DIR/pdf/fonts"
(cd "$BUILD_DIR/pdf" && zip -qr9 "$SCRIPT_DIR/pdf-layer.zip" python fonts)

rm -rf "$BUILD_DIR"
echo "==> Done:"
ls -lh "$SCRIPT_DIR"/*.zip
