"""Map subjects/categories from metadata sources onto the local genre taxonomy (suggestions only)."""

import re

from rapidfuzz import fuzz
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Genre
from app.services.text import normalize

# Common subject strings (Google categories, DNB/OL subjects, German terms) -> genre name in the seed.
SYNONYMS = {
    "juvenile fiction": "Children's",
    "juvenile nonfiction": "Children's",
    "children s stories": "Children's",
    "kinderbuch": "Children's",
    "kinderliteratur": "Children's",
    "young adult fiction": "Young adult",
    "jugendbuch": "Young adult",
    "jugendliteratur": "Young adult",
    "detective and mystery stories": "Mystery",
    "kriminalroman": "Mystery",
    "krimi": "Mystery",
    "crime": "Crime and mystery",
    "thriller": "Thriller",
    "suspense": "Thriller",
    "science fiction": "Science fiction",
    "fantasy fiction": "Fantasy",
    "fantasy": "Fantasy",
    "horror tales": "Horror",
    "horror": "Horror",
    "love stories": "Romance",
    "liebesroman": "Romance",
    "romance": "Romance",
    "historical fiction": "Historical",
    "historischer roman": "Historical",
    "humorous stories": "Comedy",
    "humor": "Comedy",
    "biography autobiography": "Biography",
    "biografie": "Biography",
    "biography": "Biography",
    "cooking": "Cookbook",
    "kochbuch": "Cookbook",
    "kochen": "Cookbook",
    "travel": "Travel",
    "reisefuhrer": "Guide book",
    "self help": "Self-help",
    "ratgeber": "Self-help",
    "poetry": "Poetry",
    "lyrik": "Poetry",
    "gedichte": "Poetry",
    "drama": "Drama",
    "comics graphic novels": "Comics and graphic novels",
    "comic": "Comics and graphic novels",
    "picture books": "Picture book",
    "bilderbuch": "Picture book",
    "history": "History",
    "geschichte": "History",
    "science": "Science",
    "nature": "Nature",
    "art": "Art",
    "music": "Music",
    "health fitness": "Health",
    "family relationships": "Parenting",
    "religion": "Religion",
    "philosophy": "Philosophy",
    "business economics": "Business and economics",
    "computers": "Computers",
    "foreign language study": "Language learning",
    "crafts hobbies": "Hobbies and crafts",
    "gardening": "Gardening",
    "true crime": "True crime",
    "essays": "Essay",
    "reference": "Reference work",
    "textbooks": "Textbook",
    "short stories": "Short stories",
    "anthologies": "Anthology",
    "dystopias": "Dystopian",
}

# Too generic to be useful on their own.
IGNORE = {"fiction", "general", "literature", "nonfiction", "roman", "belletristik", "erzahlende literatur"}


def suggest_genre_ids(db: Session, subjects: list[str], limit: int = 3) -> list[int]:
    if not subjects:
        return []
    genres = db.scalars(select(Genre)).all()
    by_name: dict[str, list[Genre]] = {}
    for g in genres:
        for label in (g.name, g.name_de):
            if label:
                by_name.setdefault(normalize(label), []).append(g)

    picked: list[int] = []

    def add(genre_list: list[Genre]) -> None:
        # Prefer the most specific (deepest) match when a name exists more than once.
        for g in genre_list:
            if g.id not in picked:
                picked.append(g.id)
                return

    for subject in subjects:
        for part in re.split(r"\s*(?:/|--|;|,|&| and | und )\s*", subject):
            key = normalize(part)
            if not key or key in IGNORE:
                continue
            target = SYNONYMS.get(key)
            if target and normalize(target) in by_name:
                add(by_name[normalize(target)])
            elif key in by_name:
                add(by_name[key])
            else:
                best = max(by_name, key=lambda n: fuzz.ratio(n, key), default=None)
                if best and fuzz.ratio(best, key) >= 92:
                    add(by_name[best])
            if len(picked) >= limit:
                return picked
    return picked
