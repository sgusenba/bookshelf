"""Adding books by ISBN: typed, scanned live in the browser, or decoded from a photo."""

from fastapi import APIRouter, Depends, Form, Request
from sqlalchemy.orm import Session
from starlette.datastructures import FormData

from app.db import get_db
from app.models import Book
from app.recognition.barcode import find_isbns
from app.routes.books import render_form
from app.routes.common import form_data, uploaded_bytes
from app.services import books as booksvc
from app.services import files, jobs
from app.services import isbn as isbnlib
from app.services.genre_map import suggest_genre_ids
from app.services.metadata import lookup_isbn
from app.web import flash, redirect, render, require_login, tr

router = APIRouter(dependencies=[Depends(require_login)])


@router.get("/scan")
def scan_page(request: Request, rapid: int = 0, added: int | None = None, db: Session = Depends(get_db)):
    last = db.get(Book, added) if added else None
    return render(request, "scan.html", db=db, rapid=bool(rapid), last=last)


@router.get("/isbn")
def isbn_lookup(request: Request, isbn: str = "", rapid: int = 0, db: Session = Depends(get_db)):
    _ = tr(request)
    isbn13 = isbnlib.to_isbn13(isbn)
    if not isbn13:
        flash(request, _("“{v}” is not a valid ISBN.", v=isbn), "error")
        return redirect(f"/scan?rapid={rapid}")

    result = lookup_isbn(db, isbn13)
    extra = {"rapid": bool(rapid)}
    if result.meta:
        genre_ids = suggest_genre_ids(db, result.meta.subjects)
        data = booksvc.BookInput.from_meta(result.meta, genre_ids)
        extra["source"] = result.meta.source.replace("+", ", ")
        if genre_ids:
            extra["suggested_note"] = _("(suggested from the book's subjects; please check)")
    else:
        data = booksvc.BookInput(title="", isbn=isbn13)
        if result.offline:
            extra["offline_isbn"] = isbn13
            extra["notice"] = _(
                "The book sources could not be reached. You can enter the details yourself, "
                "or save the ISBN now and let the app fetch the details later."
            )
        else:
            extra["notice"] = _("No details found for ISBN {isbn}. Please enter them yourself.", isbn=isbn13)

    duplicates = booksvc.find_duplicates(db, isbn13, data.title, data.authors)
    return render_form(request, db, data, duplicates=duplicates, **extra)


def _after_add(book: Book, rapid: bool):
    return redirect(f"/scan?rapid=1&added={book.id}" if rapid else f"/books/{book.id}")


def _save_pending(request: Request, db: Session, isbn13: str, rapid: bool):
    book = booksvc.create_book(db, booksvc.BookInput(title=f"ISBN {isbn13}", isbn=isbn13))
    book.metadata_pending = True
    jobs.enqueue(db, "refresh_metadata", {"book_id": book.id}, max_attempts=20, commit=False)
    db.commit()
    flash(request, tr(request)("Saved ISBN {isbn}. Details will be fetched when the sources are reachable.",
                                isbn=isbn13), "success")
    return _after_add(book, rapid)


@router.post("/isbn/pending")
def save_pending(request: Request, isbn: str = Form(...), rapid: str = Form(""),
                 db: Session = Depends(get_db)):
    isbn13 = isbnlib.to_isbn13(isbn)
    if not isbn13:
        return redirect("/scan")
    return _save_pending(request, db, isbn13, rapid == "1")


def add_scanned(request: Request, db: Session, isbn: str, rapid: bool):
    """A barcode was scanned: save the book straight away.

    Falls back to the form only when it needs a person: no details were found,
    or the library already has a book with this ISBN.
    """
    _ = tr(request)
    isbn13 = isbnlib.to_isbn13(isbn)
    if not isbn13:
        flash(request, _("“{v}” is not a valid ISBN.", v=isbn), "error")
        return redirect(f"/scan?rapid={int(rapid)}")
    if booksvc.find_duplicates(db, isbn13, "", []):
        return redirect(f"/isbn?isbn={isbn13}&rapid={int(rapid)}")

    result = lookup_isbn(db, isbn13)
    if result.meta is None:
        if result.offline:
            return _save_pending(request, db, isbn13, rapid)
        return redirect(f"/isbn?isbn={isbn13}&rapid={int(rapid)}")

    data = booksvc.BookInput.from_meta(result.meta, suggest_genre_ids(db, result.meta.subjects))
    if data.validate():
        return redirect(f"/isbn?isbn={isbn13}&rapid={int(rapid)}")
    book = booksvc.create_book(db, data)
    flash(request, _("Added “{title}”.", title=book.title), "success")
    return _after_add(book, rapid)


@router.post("/isbn/add")
def isbn_add(request: Request, isbn: str = Form(...), rapid: str = Form(""),
             db: Session = Depends(get_db)):
    return add_scanned(request, db, isbn, rapid == "1")


@router.post("/scan/photo")
def scan_photo(request: Request, form: FormData = Depends(form_data), db: Session = Depends(get_db)):
    _ = tr(request)
    rapid = form.get("rapid") == "1"
    data = uploaded_bytes(form, "photo")
    if not data:
        return redirect(f"/scan?rapid={int(rapid)}")
    try:
        img = files.open_image(data)
    except Exception:
        flash(request, _("That file is not an image."), "error")
        return redirect(f"/scan?rapid={int(rapid)}")
    isbns = find_isbns(img)
    if not isbns:
        flash(request, _("No ISBN barcode found in the photo. Try again closer and in good light, "
                         "or type the number."), "error")
        return redirect(f"/scan?rapid={int(rapid)}")
    if len(isbns) > 1:
        flash(request, _("Several barcodes found; using the first one ({isbn}).", isbn=isbns[0]), "info")
    return add_scanned(request, db, isbns[0], rapid)
