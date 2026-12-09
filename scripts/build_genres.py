"""Build app/seed/genres.yaml from the Wikipedia "List of writing genres".

Usage:
    python scripts/build_genres.py                # fetch from Wikipedia
    python scripts/build_genres.py genres.wiki    # use a saved copy of the wikitext

Only the "Fiction genres" and "Nonfiction genres" sections are used; the later
overview sections repeat most entries and add very niche (mostly theological) ones.
The output is meant to be reviewed and committed; it is seeded on first install.
"""

from __future__ import annotations

import re
import sys
import urllib.request
from pathlib import Path

import yaml

RAW_URL = "https://en.wikipedia.org/w/index.php?title=List_of_writing_genres&action=raw"
OUT = Path(__file__).resolve().parent.parent / "app" / "seed" / "genres.yaml"

SECTIONS = {"Fiction genres": "Fiction", "Nonfiction genres": "Nonfiction"}

# German names for the most common genres; everything else keeps its English name
# and can be renamed in the app.
DE = {
    "Fiction": "Belletristik",
    "Nonfiction": "Sachbuch",
    "Other forms": "Weitere Formen",
    "By age": "Nach Alter",
    "Children's": "Kinderliteratur",
    "Young adult": "Jugendbuch",
    "New adult fiction": "New Adult",
    "Classic": "Klassiker",
    "Coming-of-age": "Coming-of-Age",
    "Bildungsroman": "Bildungsroman",
    "Epic": "Epos",
    "Folklore": "Volksliteratur",
    "Fable": "Fabel",
    "Fairy tale": "Märchen",
    "Ghost story": "Geistergeschichte",
    "Legend": "Sage",
    "Myth": "Mythos",
    "Fiction/Historical": "Historischer Roman",
    "Alternate history": "Alternative Geschichte",
    "Historical fantasy": "Historische Fantasy",
    "Historical mystery": "Historischer Krimi",
    "Historical romance": "Historischer Liebesroman",
    "Nautical fiction": "Seefahrtsroman",
    "Nonsense": "Nonsens",
    "Philosophical": "Philosophischer Roman",
    "Realist": "Realismus",
    "Religious or inspirational": "Religiöse Literatur",
    "Satire": "Satire",
    "Social and political fiction": "Gesellschafts- und politischer Roman",
    "Thriller": "Thriller",
    "Thriller/Psychological": "Psychothriller",
    "Thriller/Legal": "Justizthriller",
    "Thriller/Political": "Politthriller",
    "Thriller/Conspiracy": "Verschwörungsthriller",
    "Sports Fiction": "Sportroman",
    "Fan Fiction": "Fan-Fiction",
    "Western": "Western",
    "Action and adventure": "Action und Abenteuer",
    "Spy": "Spionageroman",
    "Superhero": "Superhelden",
    "Fiction/Comedy": "Humor",
    "Parody": "Parodie",
    "Tragicomedy": "Tragikomödie",
    "Crime and mystery": "Krimi",
    "Mystery": "Kriminalroman",
    "Cozy mystery": "Cosy Crime",
    "Detective": "Detektivroman",
    "Police procedural": "Polizeiroman",
    "Whodunit": "Whodunit",
    "Noir": "Noir",
    "Nordic noir": "Skandinavien-Krimi",
    "Speculative fiction": "Spekulative Fiktion",
    "Fantasy": "Fantasy",
    "Fantasy/Dark": "Dark Fantasy",
    "High fantasy": "High Fantasy",
    "Contemporary/Urban": "Urban Fantasy",
    "Fiction/Urban": "Großstadtroman",
    "Horror": "Horror",
    "Science fiction": "Science-Fiction",
    "Dystopian": "Dystopie",
    "Utopian": "Utopie",
    "Space opera": "Space Opera",
    "Cyberpunk": "Cyberpunk",
    "Steampunk": "Steampunk",
    "Post-apocalyptic": "Postapokalypse",
    "Science fantasy": "Science-Fantasy",
    "Romance": "Liebesroman",
    "Paranormal romance": "Paranormal Romance",
    "Romantic suspense": "Romantic Suspense",
    "Academic": "Wissenschaftliche Literatur",
    "Textbook": "Lehrbuch",
    "Monograph": "Monografie",
    "Thesis": "Abschlussarbeit",
    "Bibliography": "Bibliografie",
    "Biography": "Biografie",
    "Diary": "Tagebuch",
    "Memoir": "Memoiren",
    "Cookbook": "Kochbuch",
    "Creative nonfiction": "Erzählendes Sachbuch",
    "Essay": "Essay",
    "Journalistic writing": "Journalismus",
    "Reference work": "Nachschlagewerk",
    "Self-help": "Ratgeber",
    "Travel": "Reiseliteratur",
    "Guide book": "Reiseführer",
    "True crime": "True Crime",
    "Poetry": "Lyrik",
    "Drama": "Drama",
    "Comics and graphic novels": "Comics und Graphic Novels",
    "Picture book": "Bilderbuch",
    "Anthology": "Anthologie",
    "Short stories": "Kurzgeschichten",
    "Hobbies and crafts": "Hobby und Handwerk",
    "Gardening": "Garten",
    "Nature": "Natur",
    "Art": "Kunst",
    "Music": "Musik",
    "History": "Geschichte",
    "Nonfiction/Science": "Naturwissenschaften",
    "Health": "Gesundheit",
    "Parenting": "Erziehung",
    "Religion": "Religion",
    "Philosophy": "Philosophie",
    "Business and economics": "Wirtschaft",
    "Computers": "Computer",
    "Language learning": "Sprachen lernen",
}

# Practical categories for a household library that the Wikipedia list
# treats as forms rather than genres (or leaves out).
EXTRA = [
    {"name": "Other forms", "children": [
        {"name": "Poetry"}, {"name": "Drama"}, {"name": "Short stories"}, {"name": "Anthology"},
        {"name": "Comics and graphic novels"}, {"name": "Picture book"},
    ]},
]
EXTRA_NONFICTION = [
    "History", "Science", "Nature", "Art", "Music", "Health", "Parenting", "Religion",
    "Philosophy", "Business and economics", "Computers", "Language learning",
    "Hobbies and crafts", "Gardening",
]

LINK = re.compile(r"\[\[([^\]|]+)(?:\|([^\]]+))?\]\]")


def clean_label(raw: str) -> tuple[str, str | None]:
    text = re.sub(r"<ref[^>]*/>", "", raw)
    text = re.sub(r"<ref.*?</ref>", "", text, flags=re.S)
    text = re.sub(r"<ref.*$", "", text)
    text = re.sub(r"\{\{.*?\}\}", "", text)
    text = re.sub(r"<!--.*?(-->|$)", "", text)
    first_link = LINK.search(text)
    slug = first_link.group(1).strip().replace(" ", "_") if first_link else None
    text = LINK.sub(lambda m: (m.group(2) or m.group(1)), text)
    text = text.replace("'''", "").replace("''", "")
    for sep in (":", " (", " – ", " - ", ";", "<"):
        idx = text.find(sep)
        if idx > 0:
            text = text[:idx]
    text = re.sub(r"\s+", " ", text).strip(" ,.")
    if text:
        text = text[0].upper() + text[1:]
    return text, slug


def parse(wikitext: str) -> list[dict]:
    roots: list[dict] = []
    current_root: dict | None = None
    heading_stack: list[tuple[int, dict]] = []  # (heading level, node)
    bullet_stack: list[dict] = []

    for line in wikitext.splitlines():
        h = re.match(r"^(=+)\s*(.*?)\s*\1\s*$", line)
        if h:
            level = len(h.group(1))
            title = h.group(2)
            bullet_stack = []
            if level == 2:
                if title in SECTIONS:
                    current_root = {"name": SECTIONS[title], "children": []}
                    roots.append(current_root)
                    heading_stack = [(2, current_root)]
                else:
                    current_root = None
                    heading_stack = []
                continue
            if current_root is None:
                continue
            while heading_stack and heading_stack[-1][0] >= level:
                heading_stack.pop()
            parent = heading_stack[-1][1] if heading_stack else current_root
            node = {"name": title, "children": []}
            parent["children"].append(node)
            heading_stack.append((level, node))
            continue

        if current_root is None:
            continue
        b = re.match(r"^(\*+)\s*(.*)$", line)
        if not b:
            continue
        depth = len(b.group(1))
        name, slug = clean_label(b.group(2))
        if not name or len(name) > 60:
            continue
        base = heading_stack[-1][1] if heading_stack else current_root
        bullet_stack = bullet_stack[: depth - 1]
        parent = bullet_stack[-1] if bullet_stack else base
        existing = next((c for c in parent["children"] if c["name"].lower() == name.lower()), None)
        node = existing or {"name": name, "children": []}
        if slug and "slug" not in node:
            node["slug"] = slug
        if not existing:
            parent["children"].append(node)
        bullet_stack.append(node)
    return roots


def finish(node: dict, parent: str = "") -> dict:
    out: dict = {"name": node["name"]}
    de = DE.get(f"{parent}/{node['name']}") or DE.get(node["name"])
    if de and de != node["name"]:
        out["de"] = de
    if node.get("slug"):
        out["slug"] = node["slug"]
    children = [finish(c, node["name"]) for c in node.get("children", [])]
    if children:
        out["children"] = children
    return out


def count(nodes: list[dict]) -> int:
    return sum(1 + count(n.get("children", [])) for n in nodes)


def main() -> None:
    if len(sys.argv) > 1:
        wikitext = Path(sys.argv[1]).read_text(encoding="utf-8")
    else:
        req = urllib.request.Request(RAW_URL, headers={"User-Agent": "bookshelf-genre-builder/1.0"})
        wikitext = urllib.request.urlopen(req, timeout=30).read().decode("utf-8")

    roots = parse(wikitext)
    nonfiction = next(r for r in roots if r["name"] == "Nonfiction")
    have = {c["name"].lower() for c in nonfiction["children"]}
    for name in EXTRA_NONFICTION:
        if name.lower() not in have:
            nonfiction["children"].append({"name": name, "children": []})
    roots.extend(EXTRA)

    data = [finish(r) for r in roots]
    OUT.parent.mkdir(parents=True, exist_ok=True)
    header = (
        "# Genre taxonomy, generated by scripts/build_genres.py from\n"
        "# https://en.wikipedia.org/wiki/List_of_writing_genres (CC BY-SA 4.0)\n"
        "# plus a few practical categories. Seeded on first install; edit in the app afterwards.\n"
    )
    OUT.write_text(header + yaml.safe_dump(data, allow_unicode=True, sort_keys=False), encoding="utf-8")
    print(f"wrote {OUT} with {count(data)} genres")


if __name__ == "__main__":
    main()
