"""bookshelf-admin: command-line maintenance."""

from __future__ import annotations

import argparse
import getpass
import random
import secrets
import sys
import time
from pathlib import Path

from sqlalchemy import func, select

from app.db import session_factory
from app.models import AgeGroup, Book, Genre, User


def cmd_set_password(args) -> int:
    from app.services.auth import set_password

    if args.random:
        password = secrets.token_urlsafe(12)
    elif args.password_stdin:
        password = sys.stdin.readline().rstrip(chr(10))
        if len(password) < 8:
            print("Use at least 8 characters.", file=sys.stderr)
            return 1
    else:
        password = getpass.getpass("New password: ")
        if password != getpass.getpass("Repeat: "):
            print("Passwords do not match.", file=sys.stderr)
            return 1
        if len(password) < 8:
            print("Use at least 8 characters.", file=sys.stderr)
            return 1
    with session_factory()() as db:
        set_password(db, args.username, password)
    if args.random:
        print(password)
    else:
        print(f"Password for '{args.username}' set.")
    return 0


def cmd_has_user(args) -> int:
    with session_factory()() as db:
        return 0 if db.scalar(select(func.count(User.id))) else 1


def cmd_seed(args) -> int:
    from app.services.seed import seed_age_groups, seed_genres

    with session_factory()() as db:
        genres = seed_genres(db, force=args.force)
        ages = seed_age_groups(db)
    print(f"seeded {genres} genres, {ages} age groups")
    return 0


WORDS = ("Shadow Garden River Night Winter Secret Light Stone Dream Fire Island House Letter Journey "
         "Clock Forest Mountain Sea Glass Empire Garten Nacht Sommer Reise Haus Insel Spiegel Wolf").split()
NAMES = ("Anna Ben Clara David Eva Felix Greta Hans Ida Jonas Klara Lena Max Nora Otto Paula Rosa "
         "Sam Tilda Uwe Vera").split()
SURNAMES = ("Berger Fischer Gruber Hofer Huber Kaiser Lang Maier Moser Novak Pichler Steiner Wagner "
            "Weber Winkler Wolf Smith Jones Brown Miller").split()


def cmd_generate_demo(args) -> int:
    """Create fake books (title prefix '[demo]') for performance testing."""
    from app.services import books as booksvc

    rng = random.Random(42)
    with session_factory()() as db:
        genre_ids = list(db.scalars(select(Genre.id)))
        age_ids = list(db.scalars(select(AgeGroup.id)))
        started = time.perf_counter()
        for i in range(args.count):
            data = booksvc.BookInput(
                title=f"[demo] The {rng.choice(WORDS)} of {rng.choice(WORDS)} {i}",
                authors=[f"{rng.choice(NAMES)} {rng.choice(SURNAMES)}" for _ in range(rng.choice((1, 1, 1, 2)))],
                publisher=rng.choice(["Hanser", "Fischer", "dtv", "Penguin", "Carlsen", "Rowohlt"]),
                year=rng.randint(1950, 2026), language=rng.choice(["de", "de", "en"]),
                format=rng.choice(["hardcover", "paperback"]),
                age_group_id=rng.choice(age_ids) if age_ids else None,
                genre_ids=rng.sample(genre_ids, k=min(2, len(genre_ids))) if genre_ids else [],
            )
            book = Book(title=data.title)
            db.add(book)
            booksvc.apply_input(db, book, data)
            if i % 500 == 499:
                db.commit()
                print(f"  {i + 1} books…")
        db.commit()
    print(f"created {args.count} demo books in {time.perf_counter() - started:.1f}s")
    return 0


def cmd_delete_demo(args) -> int:
    with session_factory()() as db:
        books = db.scalars(select(Book).where(Book.title.like("[demo] %"))).all()
        for book in books:
            db.delete(book)
        db.commit()
    print(f"deleted {len(books)} demo books")
    return 0


def cmd_benchmark(args) -> int:
    from app.services import books as booksvc

    queries = ["shadow", "garten nacht", "wagner", "shadwo gardn", "insel", ""]
    with session_factory()() as db:
        total = db.scalar(select(func.count(Book.id)))
        genre = db.scalar(select(Genre.id).where(Genre.parent_id.is_(None)))
        print(f"{total} books")
        for q in queries:
            for genre_id in (None, genre):
                started = time.perf_counter()
                for _ in range(5):
                    rows, n = booksvc.search_books(db, booksvc.Filters(q=q, genre_id=genre_id))
                ms = (time.perf_counter() - started) / 5 * 1000
                print(f"  q={q!r:16} genre={genre_id!s:5} -> {n:5} hits  {ms:6.1f} ms")
    return 0


def cmd_export(args) -> int:
    from app.services import exchange

    with session_factory()() as db:
        out = exchange.export_json(db) if args.format == "json" else exchange.export_csv(db)
    sys.stdout.write(out)
    return 0


def cmd_import(args) -> int:
    from app.services import exchange

    path = Path(args.file)
    with session_factory()() as db:
        created, skipped = exchange.import_rows(db, exchange.parse_upload(path.read_bytes(), path.name))
    print(f"imported {created}, skipped {skipped}")
    return 0


def cmd_cleanup(args) -> int:
    from app.worker import cleanup

    with session_factory()() as db:
        print(cleanup(db))
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="bookshelf-admin")
    sub = parser.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("set-password", help="create the login or change its password")
    p.add_argument("--username", default="admin")
    p.add_argument("--random", action="store_true", help="generate a random password and print it")
    p.add_argument("--password-stdin", action="store_true", help="read the password from standard input")
    p.set_defaults(func=cmd_set_password)
    sub.add_parser("has-user", help="exit 0 if a login exists").set_defaults(func=cmd_has_user)
    p = sub.add_parser("seed", help="insert genres and age groups")
    p.add_argument("--force", action="store_true", help="add missing seed genres to a non-empty table")
    p.set_defaults(func=cmd_seed)
    p = sub.add_parser("generate-demo", help="create demo books for performance tests")
    p.add_argument("count", type=int, nargs="?", default=5000)
    p.set_defaults(func=cmd_generate_demo)
    sub.add_parser("delete-demo", help="remove demo books").set_defaults(func=cmd_delete_demo)
    sub.add_parser("benchmark", help="time typical searches").set_defaults(func=cmd_benchmark)
    p = sub.add_parser("export", help="write the catalog to stdout")
    p.add_argument("--format", choices=["csv", "json"], default="json")
    p.set_defaults(func=cmd_export)
    p = sub.add_parser("import", help="import a CSV/JSON export")
    p.add_argument("file")
    p.set_defaults(func=cmd_import)
    sub.add_parser("cleanup", help="run housekeeping now").set_defaults(func=cmd_cleanup)
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
