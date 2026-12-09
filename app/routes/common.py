from fastapi import Request
from sqlalchemy import select
from sqlalchemy.orm import Session
from starlette.datastructures import FormData, UploadFile

from app.models import AgeGroup, Genre


async def form_data(request: Request) -> FormData:
    return await request.form()


def uploaded_bytes(form: FormData, name: str) -> bytes | None:
    value = form.get(name)
    if isinstance(value, UploadFile) and value.filename:
        data = value.file.read()
        return data or None
    return None


def genre_tree(db: Session) -> dict:
    """Return {'roots': [...], 'children': {id: [...]}} for recursive rendering."""
    genres = db.scalars(select(Genre).order_by(Genre.sort_order, Genre.name)).all()
    children: dict[int | None, list[Genre]] = {}
    for g in genres:
        children.setdefault(g.parent_id, []).append(g)
    return {"roots": children.get(None, []), "children": children, "by_id": {g.id: g for g in genres}}


def age_groups(db: Session) -> list[AgeGroup]:
    return list(db.scalars(select(AgeGroup).order_by(AgeGroup.sort_order, AgeGroup.min_age)))
