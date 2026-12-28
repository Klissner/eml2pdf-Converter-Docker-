#!/usr/bin/env bash
# Misst die Textebene je Schrift im Image (echte Noto-Schriften, poppler des Images).
#   tests/measure_scripts.sh [arm|x86]
set -euo pipefail
cd "$(dirname "$0")/.."
ARCH="${1:-arm}"
case "$ARCH" in
  arm) IMAGE="eml2pdf:dev-arm"; PLATFORM="linux/arm64" ;;
  x86) IMAGE="eml2pdf:dev-x86"; PLATFORM="linux/amd64" ;;
  *) echo "Aufruf: tests/measure_scripts.sh [arm|x86]" >&2; exit 2 ;;
esac
docker run --rm --platform "$PLATFORM" -v "$PWD/tests:/tests:ro" "$IMAGE" python /tests/measure_scripts.py 2>/dev/null
