#!/usr/bin/env bash
# eml2pdf - lokaler Build und Kurzpruefung.
#   ./build-dev.sh        ARM64 (nativ auf dem Mac M4)   -> Image eml2pdf:dev-arm
#   ./build-dev.sh x86    AMD64 (emuliert, langsam)      -> Image eml2pdf:dev-x86
# Danach: tests/smoke_test.sh [arm|x86]
set -euo pipefail
cd "$(dirname "$0")"

ARCH="${1:-arm}"
case "$ARCH" in
  arm) IMAGE="eml2pdf:dev-arm"; PLATFORM="linux/arm64"; COMPOSE=(-f docker-compose.yml) ;;
  x86) IMAGE="eml2pdf:dev-x86"; PLATFORM="linux/amd64"; COMPOSE=(-f docker-compose.yml -f docker-compose.amd64.yml) ;;
  *)   echo "Aufruf: ./build-dev.sh [arm|x86]" >&2; exit 2 ;;
esac

echo "==> Build $IMAGE ($PLATFORM)"
docker compose "${COMPOSE[@]}" build

echo "==> Pruefe das Image"
docker run --rm --platform "$PLATFORM" "$IMAGE" sh -c '
  echo "Architektur : $(uname -m)"
  python - <<PY
import weasyprint, PIL, reportlab, pypdf
print("WeasyPrint  :", weasyprint.__version__)
print("Pillow      :", PIL.__version__)
print("reportlab   :", reportlab.Version)
print("pypdf       :", pypdf.__version__)
PY
  echo "Chromium    : $(chromium --version 2>/dev/null || echo FEHLT)"
  echo "LibreOffice : $(libreoffice --version 2>/dev/null | head -1 || echo FEHLT)"
  echo "poppler     : $(pdftotext -v 2>&1 | head -1)"
  fc-list :lang=th family | sort -u | head -3 | sed "s/^/Thai-Schrift : /"
'
echo "==> Fertig. Test: tests/smoke_test.sh $ARCH"
