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
# Barcode decoding on the phone: BarcodeDetector API backed by zxing-wasm. The wasm
# version must be the one barcode-detector@3.2.5 was built against (zxing-wasm 3.1.8).
fetch "https://cdn.jsdelivr.net/npm/barcode-detector@3.2.5/dist/iife/ponyfill.js" barcode-detector.min.js
fetch "https://cdn.jsdelivr.net/npm/zxing-wasm@3.1.8/dist/reader/zxing_reader.wasm" zxing_reader.wasm
rm -f "$DEST/html5-qrcode.min.js"
