"""Book metadata from Open Library, Google Books and the Deutsche Nationalbibliothek (DNB)."""

from __future__ import annotations

import logging
import xml.etree.ElementTree as ET
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime, timedelta

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import MetadataCache
from app.services import isbn as isbnlib
from app.services.text import display_name, normalize, parse_int, parse_year

log = logging.getLogger(__name__)

SOURCES = ("openlibrary", "google", "dnb")
LANG_MAP = {
    "ger": "de", "deu": "de", "eng": "en", "fre": "fr", "fra": "fr", "spa": "es", "ita": "it",
    "dut": "nl", "nld": "nl", "por": "pt", "swe": "sv", "dan": "da", "nor": "no", "pol": "pl",
    "rus": "ru", "lat": "la", "gre": "el", "tur": "tr", "jpn": "ja", "chi": "zh", "zho": "zh",
}
MARC_NS = {"m": "http://www.loc.gov/MARC21/slim"}
HIT_TTL = timedelta(days=30)
MISS_TTL = timedelta(days=1)


@dataclass
class BookMeta:
    source: str
    title: str
    subtitle: str | None = None
    authors: list[str] = field(default_factory=list)
    publisher: str | None = None
    year: int | None = None
    language: str | None = None
    pages: int | None = None
    edition: str | None = None
    description: str | None = None
    isbn13: str | None = None
    isbn10: str | None = None
    cover_url: str | None = None
    subjects: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> BookMeta:
        known = {k: v for k, v in data.items() if k in cls.__dataclass_fields__}
        return cls(**known)

    @property
    def author_text(self) -> str:
        return ", ".join(self.authors)

    def identity(self) -> str:
        first_author = normalize(self.authors[0]).split(" ")[-1] if self.authors else ""
        return self.isbn13 or f"{normalize(self.title)}|{first_author}"


@dataclass
class LookupResult:
    meta: BookMeta | None
    sources: dict[str, BookMeta | None]
    errors: dict[str, str]

    @property
    def offline(self) -> bool:
        """True when no source could be reached at all."""
        return self.meta is None and len(self.errors) == len(SOURCES)


def _lang(code: str | None) -> str | None:
    if not code:
        return None
    code = code.strip().lower()
    return LANG_MAP.get(code, code[:2] if len(code) in (2, 3) else None)


def _client() -> httpx.Client:
    s = get_settings()
    return httpx.Client(timeout=s.http_timeout, follow_redirects=True, headers={"User-Agent": s.user_agent})


def _fill_isbns(meta: BookMeta, candidates: list[str | None]) -> BookMeta:
    for value in candidates:
        if not meta.isbn13:
            meta.isbn13 = isbnlib.to_isbn13(value)
    if meta.isbn13 and not meta.isbn10:
        meta.isbn10 = isbnlib.to_isbn10(meta.isbn13)
    return meta


# --- Open Library -------------------------------------------------------------------------------

def parse_openlibrary_data(data: dict, isbn: str | None = None) -> BookMeta | None:
    if not data or not data.get("title"):
        return None
    identifiers = data.get("identifiers", {})
    cover = data.get("cover", {})
    meta = BookMeta(
        source="openlibrary",
        title=data["title"],
        subtitle=data.get("subtitle"),
        authors=[a["name"] for a in data.get("authors", []) if a.get("name")],
        publisher=(data.get("publishers") or [{}])[0].get("name"),
        year=parse_year(data.get("publish_date")),
        pages=data.get("number_of_pages"),
        cover_url=cover.get("large") or cover.get("medium"),
        subjects=[s["name"] for s in data.get("subjects", [])[:15] if s.get("name")],
    )
    return _fill_isbns(meta, [*(identifiers.get("isbn_13") or []), *(identifiers.get("isbn_10") or []), isbn])


def parse_openlibrary_doc(doc: dict) -> BookMeta | None:
    if not doc.get("title"):
        return None
    isbns = doc.get("isbn") or []
    isbns = sorted(isbns, key=lambda v: (len(v) != 13, v))
    cover_id = doc.get("cover_i")
    languages = doc.get("language") or []
    meta = BookMeta(
        source="openlibrary",
        title=doc["title"],
        subtitle=doc.get("subtitle"),
        authors=doc.get("author_name") or [],
        publisher=(doc.get("publisher") or [None])[0],
        year=doc.get("first_publish_year"),
        language=_lang(languages[0]) if len(languages) == 1 else None,
        cover_url=f"https://covers.openlibrary.org/b/id/{cover_id}-L.jpg" if cover_id else None,
        subjects=(doc.get("subject") or [])[:15],
    )
    return _fill_isbns(meta, isbns[:5])


def openlibrary_isbn(client: httpx.Client, isbn: str) -> BookMeta | None:
    resp = client.get(
        "https://openlibrary.org/api/books",
        params={"bibkeys": f"ISBN:{isbn}", "format": "json", "jscmd": "data"},
    )
    resp.raise_for_status()
    return parse_openlibrary_data(resp.json().get(f"ISBN:{isbn}"), isbn)


def openlibrary_search(client: httpx.Client, query: str, limit: int) -> list[BookMeta]:
    resp = client.get(
        "https://openlibrary.org/search.json",
        params={
            "q": query, "limit": limit,
            "fields": "title,subtitle,author_name,isbn,publisher,first_publish_year,cover_i,language,subject",
        },
    )
    resp.raise_for_status()
    return [m for m in (parse_openlibrary_doc(d) for d in resp.json().get("docs", [])) if m]


# --- Google Books -------------------------------------------------------------------------------

def parse_google_item(item: dict) -> BookMeta | None:
    info = item.get("volumeInfo", {})
    if not info.get("title"):
        return None
    images = info.get("imageLinks", {})
    cover = images.get("thumbnail") or images.get("smallThumbnail")
    if cover:
        cover = cover.replace("http://", "https://").replace("&edge=curl", "")
    meta = BookMeta(
        source="google",
        title=info["title"],
        subtitle=info.get("subtitle"),
        authors=info.get("authors") or [],
        publisher=info.get("publisher"),
        year=parse_year(info.get("publishedDate")),
        language=_lang(info.get("language")),
        pages=info.get("pageCount") or None,
        description=info.get("description"),
        cover_url=cover,
        subjects=info.get("categories") or [],
    )
    ids = sorted(
        info.get("industryIdentifiers") or [], key=lambda i: i.get("type") != "ISBN_13"
    )
    return _fill_isbns(meta, [i.get("identifier") for i in ids])


def _google(client: httpx.Client, query: str, limit: int) -> list[BookMeta]:
    params: dict[str, str | int] = {"q": query, "maxResults": limit, "printType": "books"}
    key = get_settings().google_books_api_key
    if key:
        params["key"] = key
    resp = client.get("https://www.googleapis.com/books/v1/volumes", params=params)
    resp.raise_for_status()
    return [m for m in (parse_google_item(i) for i in resp.json().get("items", [])) if m]


def google_isbn(client: httpx.Client, isbn: str) -> BookMeta | None:
    results = _google(client, f"isbn:{isbn}", 3)
    return next((m for m in results if m.isbn13 == isbn), results[0] if results else None)


def google_search(client: httpx.Client, query: str, limit: int) -> list[BookMeta]:
    return _google(client, query, limit)


# --- Deutsche Nationalbibliothek (SRU, MARC21) --------------------------------------------------

def _subfields(record: ET.Element, tag: str) -> list[dict[str, str]]:
    out = []
    for df in record.findall(f"m:datafield[@tag='{tag}']", MARC_NS):
        codes: dict[str, str] = {}
        for sf in df.findall("m:subfield", MARC_NS):
            code = sf.get("code") or ""
            if code not in codes and sf.text:
                codes[code] = sf.text.strip()
        out.append(codes)
    return out


def _strip_marc(value: str | None) -> str | None:
    if not value:
        return None
    return value.strip().rstrip(" /:;,=").strip() or None


def parse_marc_record(record: ET.Element) -> BookMeta | None:
    title_fields = _subfields(record, "245")
    if not title_fields or not title_fields[0].get("a"):
        return None
    t = title_fields[0]
    title = _strip_marc(t.get("a")) or ""
    if t.get("n") or t.get("p"):
        title = " ".join(p for p in (title, _strip_marc(t.get("n")), _strip_marc(t.get("p"))) if p)
    authors = [display_name(f["a"]) for f in _subfields(record, "100") if f.get("a")]
    for f in _subfields(record, "700"):
        if f.get("a") and f.get("4", "aut") == "aut":
            authors.append(display_name(f["a"]))
    pub = (_subfields(record, "264") or _subfields(record, "260") or [{}])[0]
    isbns = [v for f in _subfields(record, "020") for v in (f.get("a"), f.get("9"))]
    lang = (_subfields(record, "041") or [{}])[0].get("a")
    subjects = [f["a"] for tag in ("650", "655", "689") for f in _subfields(record, tag) if f.get("a")]
    meta = BookMeta(
        source="dnb",
        title=title,
        subtitle=_strip_marc(t.get("b")),
        authors=list(dict.fromkeys(authors)),
        publisher=_strip_marc(pub.get("b")),
        year=parse_year(pub.get("c")),
        language=_lang(lang),
        pages=parse_int((_subfields(record, "300") or [{}])[0].get("a")),
        edition=_strip_marc((_subfields(record, "250") or [{}])[0].get("a")),
        subjects=list(dict.fromkeys(subjects))[:15],
    )
    _fill_isbns(meta, isbns)
    if meta.isbn13:
        meta.cover_url = f"https://portal.dnb.de/opac/mvb/cover?isbn={meta.isbn13}"
    return meta


def parse_dnb_response(xml_text: str) -> list[BookMeta]:
    root = ET.fromstring(xml_text)
    return [m for m in (parse_marc_record(r) for r in root.iter(f"{{{MARC_NS['m']}}}record")) if m]


def _dnb(client: httpx.Client, cql: str, limit: int) -> list[BookMeta]:
    resp = client.get(
        "https://services.dnb.de/sru/dnb",
        params={
            "version": "1.1", "operation": "searchRetrieve", "query": cql,
            "recordSchema": "MARC21-xml", "maximumRecords": limit,
        },
    )
    resp.raise_for_status()
    return parse_dnb_response(resp.text)


def dnb_isbn(client: httpx.Client, isbn: str) -> BookMeta | None:
    results = _dnb(client, f"num={isbn}", 3)
    return next((m for m in results if m.isbn13 == isbn), results[0] if results else None)


def dnb_search(client: httpx.Client, query: str, limit: int) -> list[BookMeta]:
    words = [w for w in normalize(query).split() if len(w) > 1][:6]
    if not words:
        return []
    return _dnb(client, " and ".join(f"woe={w}" for w in words), limit)


ISBN_PROVIDERS: dict[str, Callable[[httpx.Client, str], BookMeta | None]] = {
    "openlibrary": openlibrary_isbn, "google": google_isbn, "dnb": dnb_isbn,
}
SEARCH_PROVIDERS: dict[str, Callable[[httpx.Client, str, int], list[BookMeta]]] = {
    "openlibrary": openlibrary_search, "google": google_search, "dnb": dnb_search,
}


# --- Merging, caching, public API ---------------------------------------------------------------

def merge(results: dict[str, BookMeta | None]) -> BookMeta | None:
    found = {k: v for k, v in results.items() if v}
    if not found:
        return None
    german = any(m.language == "de" for m in found.values())
    order = ["dnb", "google", "openlibrary"] if german else ["google", "openlibrary", "dnb"]
    ranked = [found[s] for s in order if s in found]
    merged = BookMeta(source="+".join(s for s in order if s in found), title=ranked[0].title)
    for name in ("subtitle", "publisher", "year", "language", "pages", "edition", "description",
                 "isbn13", "isbn10"):
        setattr(merged, name, next((getattr(m, name) for m in ranked if getattr(m, name)), None))
    merged.authors = next((m.authors for m in ranked if m.authors), [])
    cover_order = [found[s] for s in ("openlibrary", "google", "dnb") if s in found]
    merged.cover_url = next((m.cover_url for m in cover_order if m.cover_url), None)
    merged.subjects = list(dict.fromkeys(s for m in ranked for s in m.subjects))[:30]
    return merged


def _cached(db: Session, key: str, source: str) -> tuple[bool, BookMeta | None]:
    row = db.scalar(select(MetadataCache).where(MetadataCache.key == key, MetadataCache.source == source))
    if row is None:
        return False, None
    age = datetime.now(UTC) - row.fetched_at
    if row.payload and row.payload.get("title"):
        return (age < HIT_TTL), BookMeta.from_dict(row.payload)
    return (age < MISS_TTL), None


def _store(db: Session, key: str, source: str, meta: BookMeta | None) -> None:
    row = db.scalar(select(MetadataCache).where(MetadataCache.key == key, MetadataCache.source == source))
    payload = meta.to_dict() if meta else {"none": True}
    if row is None:
        db.add(MetadataCache(key=key, source=source, payload=payload))
    else:
        row.payload = payload
        row.fetched_at = datetime.now(UTC)


def lookup_isbn(db: Session, raw_isbn: str, use_cache: bool = True) -> LookupResult:
    isbn = isbnlib.to_isbn13(raw_isbn)
    if not isbn:
        raise ValueError(f"invalid ISBN: {raw_isbn}")
    key = f"isbn:{isbn}"
    results: dict[str, BookMeta | None] = {}
    errors: dict[str, str] = {}
    todo = []
    for source in SOURCES:
        fresh, meta = _cached(db, key, source) if use_cache else (False, None)
        if fresh:
            results[source] = meta
        else:
            todo.append(source)

    if todo:
        with _client() as client, ThreadPoolExecutor(len(todo)) as pool:
            futures = {s: pool.submit(ISBN_PROVIDERS[s], client, isbn) for s in todo}
            for source, fut in futures.items():
                try:
                    meta = fut.result()
                except Exception as exc:
                    log.info("%s lookup for %s failed: %s", source, isbn, exc)
                    errors[source] = str(exc) or exc.__class__.__name__
                    continue
                results[source] = meta
                _store(db, key, source, meta)
        db.commit()

    merged = merge(results)
    if merged and not merged.isbn13:
        merged.isbn13, merged.isbn10 = isbn, isbnlib.to_isbn10(isbn)
    return LookupResult(meta=merged, sources=results, errors=errors)


def search(query: str, limit: int = 8) -> tuple[list[BookMeta], dict[str, str]]:
    """Free-text search across all sources; returns de-duplicated results and per-source errors."""
    query = query.strip()
    if not query:
        return [], {}
    results: list[BookMeta] = []
    errors: dict[str, str] = {}
    with _client() as client, ThreadPoolExecutor(len(SEARCH_PROVIDERS)) as pool:
        futures = {s: pool.submit(fn, client, query, limit) for s, fn in SEARCH_PROVIDERS.items()}
        for source, fut in futures.items():
            try:
                results.extend(fut.result())
            except Exception as exc:
                log.info("%s search for %r failed: %s", source, query, exc)
                errors[source] = str(exc) or exc.__class__.__name__
    seen: dict[str, BookMeta] = {}
    for meta in results:
        key = meta.identity()
        if key not in seen:
            seen[key] = meta
        elif not seen[key].cover_url and meta.cover_url:
            seen[key].cover_url = meta.cover_url
    return list(seen.values()), errors
