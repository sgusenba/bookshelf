"""Server-side barcode / QR decoding with zxing-cpp."""

import logging

from PIL import Image, ImageOps

from app.services import isbn as isbnlib

log = logging.getLogger(__name__)


def _read(img: Image.Image) -> list[str]:
    import zxingcpp

    try:
        results = zxingcpp.read_barcodes(img)
    except Exception as exc:  # unsupported image modes etc.
        log.warning("barcode decoding failed: %s", exc)
        return []
    return [r.text for r in results if r.text]


def find_isbns(img: Image.Image) -> list[str]:
    """Return ISBN-13s found in EAN-13 barcodes or QR codes in the image."""
    texts = _read(img)
    if not texts:
        # Small or low-contrast barcodes: retry on an enlarged grayscale copy.
        gray = ImageOps.autocontrast(img.convert("L"))
        if max(gray.size) < 1600:
            factor = 1600 / max(gray.size)
            gray = gray.resize((int(gray.width * factor), int(gray.height * factor)))
        texts = _read(gray)
    found: list[str] = []
    for text in texts:
        for isbn in isbnlib.extract_isbns(text):
            if isbn not in found:
                found.append(isbn)
    return found
