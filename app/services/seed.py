from importlib import resources

import yaml
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import AgeGroup, Genre


def _load(name: str) -> list[dict]:
    text = resources.files("app.seed").joinpath(name).read_text(encoding="utf-8")
    return yaml.safe_load(text) or []


def seed_genres(db: Session, force: bool = False) -> int:
    """Insert the genre taxonomy. Only runs on an empty table unless force=True."""
    if not force and db.scalar(select(func.count(Genre.id))):
        return 0
    created = 0

    def insert(nodes: list[dict], parent: Genre | None) -> None:
        nonlocal created
        for order, node in enumerate(nodes):
            same_parent = Genre.parent_id == parent.id if parent else Genre.parent_id.is_(None)
            existing = db.scalar(select(Genre).where(Genre.name == node["name"], same_parent))
            genre = existing or Genre(
                name=node["name"], name_de=node.get("de"), wikipedia_slug=node.get("slug"),
                parent=parent, sort_order=order,
            )
            if not existing:
                db.add(genre)
                db.flush()
                created += 1
            insert(node.get("children", []), genre)

    insert(_load("genres.yaml"), None)
    db.commit()
    return created


def seed_age_groups(db: Session) -> int:
    if db.scalar(select(func.count(AgeGroup.id))):
        return 0
    rows = _load("age_groups.yaml")
    for order, row in enumerate(rows):
        db.add(AgeGroup(
            name=row["name"], name_de=row.get("de"), min_age=row.get("min_age"),
            max_age=row.get("max_age"), sort_order=order,
        ))
    db.commit()
    return len(rows)
