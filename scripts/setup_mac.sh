#!/usr/bin/env bash
# Instalación en macOS (Intel o Apple Silicon). Ejecutar desde la carpeta del proyecto:
#   bash scripts/setup_mac.sh
set -euo pipefail
cd "$(dirname "$0")/.."

if ! command -v brew >/dev/null 2>&1; then
  echo "Falta Homebrew. Instálalo desde https://brew.sh y vuelve a ejecutar este script."
  exit 1
fi

echo "==> Dependencias del sistema (ffmpeg con VideoToolbox, Python 3.12)"
brew list ffmpeg >/dev/null 2>&1 || brew install ffmpeg
brew list python@3.12 >/dev/null 2>&1 || brew install python@3.12
PY="$(brew --prefix python@3.12)/bin/python3.12"

echo "==> Entorno virtual .venv"
[ -d .venv ] || "$PY" -m venv .venv
# shellcheck disable=SC1091
source .venv/bin/activate
pip install --upgrade pip wheel >/dev/null
pip install -r requirements.txt
pip install -e .

echo "==> Fuente para subtítulos (Montserrat, licencia OFL)"
mkdir -p media/assets/fonts
if ! ls media/assets/fonts/Montserrat* >/dev/null 2>&1; then
  curl -fsSL -o media/assets/fonts/Montserrat.ttf \
    "https://github.com/google/fonts/raw/main/ofl/montserrat/Montserrat%5Bwght%5D.ttf" || \
    echo "   (no se pudo descargar; se usará la fuente del sistema)"
fi

factory init
factory doctor
echo
echo "Listo. Siguiente paso: docs/GOOGLE_CLOUD.md (autorizar YouTube) y luego:"
echo "  source .venv/bin/activate && factory auth"
