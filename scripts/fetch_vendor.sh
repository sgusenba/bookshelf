#!/usr/bin/env bash
# Download pinned front-end libraries into app/static/vendor (run by install.sh).
set -euo pipefail

DEST="$(cd "$(dirname "$0")/.." && pwd)/app/static/vendor"
mkdir -p "$DEST"

fetch() {
  local url="$1" file="$2"
  if [[ -s "$DEST/$file" ]]; then
    return
  fi
  echo "  downloading $file"
  curl -fsSL --retry 3 "$url" -o "$DEST/$file.tmp"
  mv "$DEST/$file.tmp" "$DEST/$file"
}

fetch "https://cdn.jsdelivr.net/npm/@picocss/pico@2.0.6/css/pico.min.css" pico.min.css
fetch "https://cdn.jsdelivr.net/npm/htmx.org@2.0.4/dist/htmx.min.js" htmx.min.js
fetch "https://cdn.jsdelivr.net/npm/html5-qrcode@2.3.8/html5-qrcode.min.js" html5-qrcode.min.js
