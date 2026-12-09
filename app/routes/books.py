from urllib.parse import quote_plus

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse
from markupsafe import escape
from sqlalchemy.orm import Session
from starlette.datastructures import FormData

from app.db import get_db
from app.models import Book, ScanDetection
from app.routes.common import age_groups, form_data, genre_tree, uploaded_bytes
from app.services import books as booksvc
from app.services import files
from app.services.text import parse_int
from app.web import flash, redirect, render, require_login, tr

router = APIRouter(dependencies=[Depends(require_login)])


def render_form(request: Request, db: Session, data: booksvc.BookInput, book: Book | None = None,
                status_code: int = 200, **extra):
    tree = genre_tree(db)
    open_genres: set[int] = set()  # expand the branches that contain a selected genre
    for gid in data.genre_ids:
        genre = tree["by_id"].get(gid)
        while genre is not None and genre.parent_id and genre.parent_id not in open_genres:
            open_genres.add(genre.parent_id)
            genre = tree["by_id"].get(genre.parent_id)
    return render(
        request, "books/form.html", db=db, status_code=status_code,
        data=data, book=book, tree=tree, age_groups=age_groups(db),
        selected_genres=set(data.genre_ids), open_genres=open_genres, **extra,
    )


@router.get("/")
def book_list(
    request: Request,
    q: str = "",
    genre: str = "",
    age: str = "",
    language: str = "",
    format: str = "",
    year_from: str = "",
    year_to: str = "",
    sort: str = "",
    page: int = 1,
    view: str = "",
    db: Session = Depends(get_db),
):
    filters = booksvc.Filters(
        q=q, genre_id=parse_int(genre), age_group_id=parse_int(age), language=language or None,
        format=format or None, year_from=parse_int(year_from), year_to=parse_int(year_to),
        sort=sort, page=max(1, page),
    )
    view = view if view in ("grid", "table") else request.cookies.get("view", "grid")
    results, total = booksvc.search_books(db, filters)
    pages = max(1, -(-total // filters.per_page))
    template = "books/_results.html" if request.headers.get("HX-Target") == "results" else "books/list.html"
    response = render(
        request, template, db=db, books=results, total=total, f=filters, pages=pages, view=view,
        tree=genre_tree(db), age_groups=age_groups(db), languages=booksvc.languages_in_use(db),
        qs_base="".join(f"{k}={quote_plus(v)}&" for k, v in request.query_params.items() if k != "page"),
    )
    response.set_cookie("view", view, max_age=60 * 60 * 24 * 365, samesite="lax")
    return response


@router.get("/books/new")
def new_book(request: Request, title: str = "", db: Session = Depends(get_db)):
    return render_form(request, db, booksvc.BookInput(title=title))


@router.post("/books")
def create_book(request: Request, form: FormData = Depends(form_data), db: Session = Depends(get_db)):
    _ = tr(request)
    data = booksvc.BookInput.from_form(form)
    extra = {
        "detection_id": form.get("detection_id") or "",
        "rapid": form.get("rapid") == "1",
        "source": form.get("source") or "",
    }
    errors = [_(e) for e in data.validate()]
    if errors:
        return render_form(request, db, data, errors=errors, status_code=422, **extra)

    if form.get("confirm_duplicate") != "1":
        dups = booksvc.find_duplicates(db, data.isbn, data.title, data.authors)
        if dups:
            return render_form(request, db, data, duplicates=dups, **extra)

    cover = uploaded_bytes(form, "cover")
    book = booksvc.create_book(db, data)
    if cover:
        book.cover_path = files.save_image(cover, "covers", max_side=800)
    detection_id = parse_int(extra["detection_id"])
    if detection_id and (det := db.get(ScanDetection, detection_id)):
        det.status, det.book_id = "accepted", book.id
    db.commit()

    flash(request, _("Saved “{title}”.", title=book.title), "success")
    if extra["rapid"]:
        return redirect(f"/scan?rapid=1&added={book.id}")
    if detection_id:
        return redirect("/review")
    return redirect(f"/books/{book.id}")


@router.get("/books/{book_id}")
def book_detail(request: Request, book_id: int, db: Session = Depends(get_db)):
    book = db.get(Book, book_id)
    if not book:
        raise HTTPException(404)
    return render(request, "books/detail.html", db=db, book=book)


@router.get("/books/{book_id}/edit")
def edit_book(request: Request, book_id: int, db: Session = Depends(get_db)):
    book = db.get(Book, book_id)
    if not book:
        raise HTTPException(404)
    data = booksvc.BookInput(
        title=book.title, subtitle=book.subtitle, authors=[a.name for a in book.authors],
        isbn=book.isbn13 or book.isbn10, publisher=book.publisher.name if book.publisher else None,
        year=book.year, language=book.language, edition=book.edition, pages=book.pages,
        format=book.format, description=book.description, age_group_id=book.age_group_id,
        min_age=book.min_age, copies=book.copies, notes=book.notes,
        genre_ids=[g.id for g in book.genres],
    )
    return render_form(request, db, data, book=book)


@router.post("/books/{book_id}")
def update_book(request: Request, book_id: int, form: FormData = Depends(form_data),
                db: Session = Depends(get_db)):
    _ = tr(request)
    book = db.get(Book, book_id)
    if not book:
        raise HTTPException(404)
    data = booksvc.BookInput.from_form(form)
    errors = [_(e) for e in data.validate()]
    if errors:
        return render_form(request, db, data, book=book, errors=errors, status_code=422)
    if form.get("remove_cover") == "1":
        files.delete_file(book.cover_path)
        book.cover_path = None
    cover = uploaded_bytes(form, "cover")
    if cover:
        files.delete_file(book.cover_path)
        book.cover_path = files.save_image(cover, "covers", max_side=800)
    booksvc.apply_input(db, book, data)
    book.metadata_pending = False
    db.commit()
    flash(request, _("Saved “{title}”.", title=book.title), "success")
    return redirect(f"/books/{book.id}")


@router.post("/books/{book_id}/delete")
def delete_book(request: Request, book_id: int, db: Session = Depends(get_db)):
    book = db.get(Book, book_id)
    if not book:
        raise HTTPException(404)
    title = book.title
    booksvc.delete_book(db, book)
    flash(request, tr(request)("Deleted “{title}”.", title=title), "success")
    return redirect("/")


@router.get("/authors/suggest", response_class=HTMLResponse)
def author_suggest(q: str = "", db: Session = Depends(get_db)) -> str:
    return "".join(f'<option value="{escape(n)}"></option>' for n in booksvc.author_suggestions(db, q))

