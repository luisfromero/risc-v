#!/usr/bin/env bash
# Compila la web (Flutter) para https://vereda.uma.es/riscv/ y la publica en vereda2.
# Uso (desde Git Bash, en la raíz del repo):  replica/deploy-web-vereda.sh
# Requiere: Flutter (FLUTTER=ruta a flutter si no está en el PATH) y el host
# "vereda2" en ~/.ssh/config. Ver replica/README.md.
set -euo pipefail

FLUTTER="${FLUTTER:-flutter}"
command -v "$FLUTTER" >/dev/null 2>&1 || FLUTTER=/d/dev/flutter/bin/flutter
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
OUT=build/web-vereda

cd "$ROOT/simulator_ui"
# MSYS_NO_PATHCONV: evita que Git Bash convierta "/riscv/" en "C:/Program Files/Git/riscv/".
MSYS_NO_PATHCONV=1 "$FLUTTER" build web --release \
  --base-href /riscv/ \
  --dart-define=API_URL=https://vereda.uma.es/riscv-api \
  --dart-define=API_FALLBACK_URL= \
  --output "$OUT"

# Sube a un directorio nuevo y lo cambia de golpe, para no servir una copia a medias.
tar czf - -C "$OUT" . | ssh vereda2 '
  set -e
  rm -rf /var/www/riscv-ui.new && mkdir -p /var/www/riscv-ui.new
  tar xzf - -C /var/www/riscv-ui.new
  [ -d /var/www/riscv-ui ] && mv /var/www/riscv-ui /var/www/riscv-ui.old
  mv /var/www/riscv-ui.new /var/www/riscv-ui
  rm -rf /var/www/riscv-ui.old'

echo "https://vereda.uma.es/riscv/ -> $(curl -s -o /dev/null -w "%{http_code}" https://vereda.uma.es/riscv/)"
