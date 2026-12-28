#!/usr/bin/env bash
# eml2pdf Smoke-Test: verarbeitet synthetische Test-EMLs im Container und prueft das Ergebnis
# (Seiten, Textebene, Thai-Text ohne Leerzeichen-Fehler, Engine-Auswahl).
#   tests/smoke_test.sh        ARM64 (Image eml2pdf:dev-arm)
#   tests/smoke_test.sh x86    AMD64 (Image eml2pdf:dev-x86, emuliert)
set -euo pipefail
cd "$(dirname "$0")/.."

ARCH="${1:-arm}"
case "$ARCH" in
  arm) IMAGE="eml2pdf:dev-arm"; PLATFORM="linux/arm64" ;;
  x86) IMAGE="eml2pdf:dev-x86"; PLATFORM="linux/amd64" ;;
  *)   echo "Aufruf: tests/smoke_test.sh [arm|x86]" >&2; exit 2 ;;
esac
docker image inspect "$IMAGE" >/dev/null 2>&1 || { echo "Image $IMAGE fehlt. Zuerst: ./build-dev.sh $ARCH" >&2; exit 1; }

WORK="tests/work/$ARCH"
[ -d "$WORK" ] && rm -rf "$WORK"
mkdir -p "$WORK"/{input,consume,archiv,archiv-e-rechnung,error}

echo "==> Testdaten erzeugen (tests/testdata)"
docker run --rm --platform "$PLATFORM" -v "$PWD/tests:/tests" "$IMAGE" \
  python /tests/make_testdata.py /tests/testdata
cp tests/testdata/*.eml "$WORK/input/"

echo "==> Smoke-Test im Container ($ARCH)"
set +e
docker run --rm --platform "$PLATFORM" -e TZ=Asia/Bangkok \
  -v "$PWD/$WORK/input:/input" \
  -v "$PWD/$WORK/consume:/consume" \
  -v "$PWD/$WORK/archiv:/app/archiv" \
  -v "$PWD/$WORK/archiv-e-rechnung:/app/archiv-e-rechnung" \
  -v "$PWD/$WORK/error:/app/error" \
  -v "$PWD/config.json:/config.json:ro" \
  -v "$PWD/tests:/tests:ro" \
  "$IMAGE" python /tests/run_in_container.py
RC=$?
set -e
echo "==> Ergebnis-PDFs: $WORK/consume   Log: $WORK/error/eml2pdf.log"
exit $RC
