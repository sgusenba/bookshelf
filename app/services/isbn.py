import re

_CLEAN = re.compile(r"[^0-9Xx]")
_CANDIDATE = re.compile(r"(?:97[89][\s-]?)?(?:\d[\s-]?){9}[\dXx]")


def clean(value: str | None) -> str:
    return _CLEAN.sub("", value or "").upper()


def is_valid_isbn10(isbn: str) -> bool:
    if not re.fullmatch(r"\d{9}[\dX]", isbn):
        return False
    total = sum((10 - i) * (10 if ch == "X" else int(ch)) for i, ch in enumerate(isbn))
    return total % 11 == 0


def is_valid_isbn13(isbn: str) -> bool:
    if not re.fullmatch(r"97[89]\d{10}", isbn):
        return False
    total = sum(int(ch) * (1 if i % 2 == 0 else 3) for i, ch in enumerate(isbn))
    return total % 10 == 0


def is_valid(value: str | None) -> bool:
    isbn = clean(value)
    return is_valid_isbn13(isbn) or is_valid_isbn10(isbn)


def to_isbn13(value: str | None) -> str | None:
    isbn = clean(value)
    if is_valid_isbn13(isbn):
        return isbn
    if is_valid_isbn10(isbn):
        core = "978" + isbn[:9]
        check = (10 - sum(int(ch) * (1 if i % 2 == 0 else 3) for i, ch in enumerate(core)) % 10) % 10
        return core + str(check)
    return None


def to_isbn10(value: str | None) -> str | None:
    isbn = clean(value)
    if is_valid_isbn10(isbn):
        return isbn
    if is_valid_isbn13(isbn) and isbn.startswith("978"):
        core = isbn[3:12]
        check = (11 - sum((10 - i) * int(ch) for i, ch in enumerate(core)) % 11) % 11
        return core + ("X" if check == 10 else str(check))
    return None


def extract_isbns(text: str | None) -> list[str]:
    """Find valid ISBNs in free text (OCR output, QR payloads); returns ISBN-13s, unique, in order."""
    found: list[str] = []
    for match in _CANDIDATE.finditer(text or ""):
        isbn13 = to_isbn13(match.group(0))
        if isbn13 and isbn13 not in found:
            found.append(isbn13)
    return found
