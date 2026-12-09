import re
import unicodedata

_SPACE = re.compile(r"\s+")
_NON_WORD = re.compile(r"[^\w\s]")


def normalize(text: str | None) -> str:
    """Lowercase, strip accents/umlauts (ä -> a, ß -> ss) and punctuation, collapse spaces."""
    if not text:
        return ""
    text = text.replace("ß", "ss").replace("ẞ", "ss")
    text = unicodedata.normalize("NFKD", text)
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    text = _NON_WORD.sub(" ", text.lower())
    return _SPACE.sub(" ", text).strip()


def sort_name(name: str) -> str:
    """'Joanne K. Rowling' -> 'Rowling, Joanne K.'"""
    name = name.strip()
    if "," in name or " " not in name:
        return name
    first, _, last = name.rpartition(" ")
    return f"{last}, {first}"


def display_name(name: str) -> str:
    """'Rowling, Joanne K.' -> 'Joanne K. Rowling' (library catalogs use inverted names)."""
    name = _SPACE.sub(" ", name).strip().strip(",")
    if name.count(",") == 1:
        last, first = (p.strip() for p in name.split(","))
        if first and last:
            return f"{first} {last}"
    return name


def parse_year(value: str | int | None) -> int | None:
    if value is None:
        return None
    match = re.search(r"(1[4-9]\d\d|20\d\d)", str(value))
    return int(match.group(1)) if match else None


def parse_int(value: str | int | None) -> int | None:
    if value is None or value == "":
        return None
    match = re.search(r"\d+", str(value))
    return int(match.group(0)) if match else None
