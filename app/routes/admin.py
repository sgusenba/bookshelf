"""Managing the genre taxonomy and the reading-age groups."""

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from sqlalchemy import delete, func, insert, select, update
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import AgeGroup, Book, Genre, book_genres
from app.routes.common import age_groups, genre_tree
from app.services.books import genre_with_descendants
from app.services.text import parse_int
from app.web import flash, redirect, render, require_login, tr

router = APIRouter(dependencies=[Depends(require_login)])


def _book_counts(db: Session) -> dict[int, int]:
    rows = db.execute(select(book_genres.c.genre_id, func.count()).group_by(book_genres.c.genre_id))
    return dict(rows.all())


@router.get("/genres")
def genres(request: Request, db: Session = Depends(get_db)):
    return render(request, "admin/genres.html", db=db, tree=genre_tree(db), counts=_book_counts(db))


@router.post("/genres")
def add_genre(
    request: Request,
    name: str = Form(...),
    name_de: str = Form(""),
    parent_id: str = Form(""),
    db: Session = Depends(get_db),
):
    parent = parse_int(parent_id)
    db.add(Genre(name=name.strip(), name_de=name_de.strip() or None, parent_id=parent, sort_order=999))
    db.commit()
    flash(request, tr(request)("Genre added."), "success")
    return redirect(f"/genres/{parent}" if parent else "/genres")


@router.get("/genres/{genre_id}")
def genre_detail(request: Request, genre_id: int, db: Session = Depends(get_db)):
    genre = db.get(Genre, genre_id)
    if not genre:
        raise HTTPException(404)
    descendants = set(genre_with_descendants(db, genre_id))
    ancestors, parent = [], genre.parent
    while parent is not None and len(ancestors) < 20:
        ancestors.insert(0, parent)
        parent = parent.parent
    return render(
        request, "admin/genre.html", db=db, genre=genre, tree=genre_tree(db), counts=_book_counts(db),
        excluded=descendants, ancestors=ancestors,
    )


@router.post("/genres/{genre_id}")
def update_genre(
    request: Request,
    genre_id: int,
    name: str = Form(...),
    name_de: str = Form(""),
    parent_id: str = Form(""),
    db: Session = Depends(get_db),
):
    genre = db.get(Genre, genre_id)
    if not genre:
        raise HTTPException(404)
    new_parent = parse_int(parent_id)
    if new_parent and new_parent in genre_with_descendants(db, genre_id):
        flash(request, tr(request)("A genre cannot be moved below itself."), "error")
        return redirect(f"/genres/{genre_id}")
    genre.name = name.strip()
    genre.name_de = name_de.strip() or None
    genre.parent_id = new_parent
    db.commit()
    flash(request, tr(request)("Genre saved."), "success")
    return redirect(f"/genres/{genre_id}")


@router.post("/genres/{genre_id}/merge")
def merge_genre(request: Request, genre_id: int, target_id: int = Form(...), db: Session = Depends(get_db)):
    """Move all books and sub-genres of this genre to the target genre, then delete it."""
    source, target = db.get(Genre, genre_id), db.get(Genre, target_id)
    if not source or not target or source.id == target.id:
        raise HTTPException(400)
    if target.id in genre_with_descendants(db, genre_id):
        flash(request, tr(request)("Cannot merge a genre into one of its own sub-genres."), "error")
        return redirect(f"/genres/{genre_id}")
    already = select(book_genres.c.book_id).where(book_genres.c.genre_id == target.id)
    db.execute(
        insert(book_genres).from_select(
            ["book_id", "genre_id"],
            select(book_genres.c.book_id, target.id).where(
                book_genres.c.genre_id == source.id, book_genres.c.book_id.not_in(already)
            ),
        )
    )
    db.execute(update(Genre).where(Genre.parent_id == source.id).values(parent_id=target.id))
    db.execute(delete(book_genres).where(book_genres.c.genre_id == source.id))
    db.delete(source)
    db.commit()
    flash(request, tr(request)("Genres merged."), "success")
    return redirect(f"/genres/{target.id}")


@router.post("/genres/{genre_id}/delete")
def delete_genre(request: Request, genre_id: int, db: Session = Depends(get_db)):
    genre = db.get(Genre, genre_id)
    if not genre:
        raise HTTPException(404)
    parent = genre.parent_id
    # Keep sub-genres by moving them up one level.
    db.execute(update(Genre).where(Genre.parent_id == genre.id).values(parent_id=parent))
    db.delete(genre)
    db.commit()
    flash(request, tr(request)("Genre deleted. Books keep their other genres."), "success")
    return redirect(f"/genres/{parent}" if parent else "/genres")


@router.get("/age-groups")
def age_group_list(request: Request, db: Session = Depends(get_db)):
    counts = dict(db.execute(select(Book.age_group_id, func.count()).group_by(Book.age_group_id)).all())
    return render(request, "admin/age_groups.html", db=db, groups=age_groups(db), counts=counts)


@router.post("/age-groups")
def save_age_group(
    request: Request,
    group_id: str = Form(""),
    name: str = Form(...),
    name_de: str = Form(""),
    min_age: str = Form(""),
    max_age: str = Form(""),
    db: Session = Depends(get_db),
):
    gid = parse_int(group_id)
    group = db.get(AgeGroup, gid) if gid else None
    if group is None:
        group = AgeGroup(sort_order=100)
        db.add(group)
    group.name = name.strip()
    group.name_de = name_de.strip() or None
    group.min_age = parse_int(min_age)
    group.max_age = parse_int(max_age)
    if group.min_age is not None:
        group.sort_order = group.min_age
    db.commit()
    flash(request, tr(request)("Age group saved."), "success")
    return redirect("/age-groups")


@router.post("/age-groups/{group_id}/delete")
def delete_age_group(request: Request, group_id: int, db: Session = Depends(get_db)):
    group = db.get(AgeGroup, group_id)
    if group:
        db.delete(group)
        db.commit()
        flash(request, tr(request)("Age group deleted."), "success")
    return redirect("/age-groups")
