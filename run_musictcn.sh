#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"

if command -v python3 >/dev/null 2>&1; then
  exec python3 musictcn_ui.py
elif command -v python >/dev/null 2>&1; then
  exec python musictcn_ui.py
else
  echo "[ERROR] No se encontró Python 3. Instalalo o descargá el binario desde GitHub Releases."
  exit 1
fi
