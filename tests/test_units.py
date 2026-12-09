"""Tests that need no database or network."""

from pathlib import Path
from xml.etree import ElementTree as ET

import numpy as np
import pytest

from app.i18n import translator
from app.recognition.ocr import OcrLine, build_query
from app.recognition.scoring import classify, score_candidate
from app.recognition.segment import split_spines
from app.services import isbn
from app.services.metadata import BookMeta, merge, parse_dnb_response, parse_google_item, parse_openlibrary_data
from app.services.text import display_name, normalize, parse_year, sort_name


@pytest.mark.parametrize(
    "value, expected",
    [
        ("978-3-551-55167-2", "9783551551672"),
        ("3551551677", "9783551551672"),
        ("0-306-40615-2", "9780306406157"),
        ("123", None),
        ("9783551551673", None),  # wrong check digit
    ],
)
def test_to_isbn13(value, expected):
    assert isbn.to_isbn13(value) == expected


def test_isbn10_roundtrip_with_x():
    assert isbn.is_valid_isbn10("080442957X")
    assert isbn.to_isbn10(isbn.to_isbn13("080442957X")) == "080442957X"


def test_extract_isbns_from_text():
    text = "ISBN 978-3-551-55167-2 · Preis 12,00 € · 0-306-40615-2"
    assert isbn.extract_isbns(text) == ["9783551551672", "9780306406157"]


def test_normalize_and_names():
    assert normalize("Die Straße  der Ölsardinen!") == "die strasse der olsardinen"
    assert sort_name("Joanne K. Rowling") == "Rowling, Joanne K."
    assert display_name("Rowling, Joanne K.") == "Joanne K. Rowling"
    assert parse_year("c1998, 3. Aufl.") == 1998


def test_translator():
    de = translator("de")
    assert de("Books") == "Bücher"
    assert de("{n} books", n=3) == "3 Bücher"
    assert translator("en")("{n} books", n=3) == "3 books"


def test_all_template_strings_have_german_translations():
    import re

    from app.translations_de import DE

    root = Path(__file__).resolve().parent.parent / "app" / "templates"
    missing = set()
    for path in root.rglob("*.html"):
        for m in re.finditer(r"""_\(\s*(["'])((?:(?!\1).)*)\1""", path.read_text(encoding="utf-8")):
            if m.group(2) not in DE and m.group(2) not in ("Genres", "Format", "Cover"):
                missing.add(m.group(2))
    assert not missing, missing


def test_score_prefers_right_book():
    right = BookMeta(source="x", title="Der Schwarm", authors=["Frank Schätzing"])
    wrong = BookMeta(source="x", title="Der Schatz im Silbersee", authors=["Karl May"])
    text = "FRANK SCHATZING | DER SCHWARM | Fischer"
    assert score_candidate(text, right) > 0.85
    assert score_candidate(text, wrong) < score_candidate(text, right) - 0.3


def test_short_fragment_does_not_match_long_title():
    meta = BookMeta(source="x", title="The Hobbit or There and Back Again", authors=["J. R. R. Tolkien"])
    assert score_candidate("the", meta) < 0.5


def test_classify():
    assert classify(0.9, 0.85, 0.5) == "matched"
    assert classify(0.6, 0.85, 0.5) == "needs_review"
    assert classify(0.2, 0.85, 0.5) == "no_match"


def test_build_query_prefers_big_text():
    lines = [OcrLine("Roman", 20, 90), OcrLine("DER SCHWARM", 60, 85), OcrLine("Frank Schätzing", 30, 80),
             OcrLine("|||", 10, 40)]
    assert build_query(lines) == "SCHWARM Frank Schätzing"  # "der" and "Roman" are stopwords


def test_split_spines_on_synthetic_shelf():
    rng = np.random.default_rng(1)
    img = np.zeros((600, 800, 3), dtype=np.uint8)
    x = 0
    widths = [70, 110, 60, 90, 130, 80, 100, 160]
    for w in widths:
        img[:, x:x + w] = rng.integers(40, 220, size=3)
        img[:, x:x + 2] = 15  # dark gap between books
        x += w
    regions = split_spines(img)
    assert abs(len(regions) - len(widths)) <= 1
    assert all(r.vertical for r in regions)


def test_split_spines_falls_back_to_whole_image():
    img = np.full((400, 300, 3), 128, dtype=np.uint8)
    regions = split_spines(img)
    assert len(regions) == 1 and regions[0].width == 300


def test_parse_openlibrary_and_google_and_merge():
    ol = parse_openlibrary_data({
        "title": "Der Schwarm", "authors": [{"name": "Frank Schätzing"}], "publishers": [{"name": "KiWi"}],
        "publish_date": "2004", "number_of_pages": 992, "identifiers": {"isbn_13": ["9783462033748"]},
        "cover": {"large": "https://covers.openlibrary.org/b/id/1-L.jpg"}, "subjects": [{"name": "Thriller"}],
    })
    google = parse_google_item({"volumeInfo": {
        "title": "Der Schwarm", "authors": ["Frank Schätzing"], "language": "de", "publishedDate": "2004-03-01",
        "description": "Roman", "industryIdentifiers": [{"type": "ISBN_13", "identifier": "9783462033748"}],
        "categories": ["Fiction"],
    }})
    assert ol.isbn13 == "9783462033748" and ol.isbn10 == "3462033743"
    merged = merge({"openlibrary": ol, "google": google, "dnb": None})
    assert merged.language == "de"
    assert merged.cover_url.startswith("https://covers.openlibrary.org")
    assert merged.description == "Roman"
    assert set(merged.subjects) == {"Thriller", "Fiction"}


DNB_XML = """<?xml version="1.0"?>
<searchRetrieveResponse xmlns="http://www.loc.gov/zing/srw/"><records><record><recordData>
<record xmlns="http://www.loc.gov/MARC21/slim">
  <datafield tag="020" ind1=" " ind2=" "><subfield code="a">9783551551672</subfield></datafield>
  <datafield tag="041" ind1=" " ind2=" "><subfield code="a">ger</subfield></datafield>
  <datafield tag="100" ind1="1" ind2=" "><subfield code="a">Rowling, J. K.</subfield></datafield>
  <datafield tag="245" ind1="1" ind2="0"><subfield code="a">Harry Potter und der Stein der Weisen /</subfield></datafield>
  <datafield tag="264" ind1=" " ind2="1"><subfield code="b">Carlsen</subfield><subfield code="c">1998</subfield></datafield>
  <datafield tag="300" ind1=" " ind2=" "><subfield code="a">334 S.</subfield></datafield>
  <datafield tag="700" ind1="1" ind2=" "><subfield code="a">Fritz, Klaus</subfield><subfield code="4">trl</subfield></datafield>
</record></recordData></record></records></searchRetrieveResponse>"""


def test_parse_dnb_marc():
    [meta] = parse_dnb_response(DNB_XML)
    assert meta.title == "Harry Potter und der Stein der Weisen"
    assert meta.authors == ["J. K. Rowling"]  # the translator is not an author
    assert (meta.publisher, meta.year, meta.pages, meta.language) == ("Carlsen", 1998, 334, "de")
    assert meta.isbn13 == "9783551551672"
    ET.fromstring(DNB_XML)
