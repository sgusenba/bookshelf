# Bookshelf – Implementation Plan

This plan builds on [SPEC.md](SPEC.md). Each phase ends with something usable that is deployed to the LXC container.

---

## Phase 0 – Foundations

**Goal:** an empty app that installs from GitHub onto a fresh container.

- Repo layout:
  ```
  bookshelf/
    app/            FastAPI app (routes, templates, static)
    app/db/         SQLAlchemy models, Alembic migrations
    app/services/   metadata lookup, isbn utils, recognition pipeline
    worker/         background job runner
    seed/           genres.yaml, age_groups.yaml
    deploy/         systemd units, Caddyfile template, lxc/ helper
    tests/
    install.sh
    pyproject.toml  (+ uv/pip-tools lockfile)
  ```
- Tooling: `ruff`, `pytest`, and GitHub Actions CI (lint + tests against a Postgres service container).
- `install.sh` (idempotent): packages → user/dirs → clone/pull → venv → DB + extensions → env file → migrate → seed → systemd → Caddy.
- `deploy/lxc/create-container.sh`: a Proxmox host-side helper (`pct create …` with the recommended sizes from SPEC §1.4) that starts the container and runs `install.sh` inside it.
- Login (one user), health endpoint, base layout (mobile-first, PWA manifest).
- i18n from day one: Babel/gettext, German + English translation files, language switch in the header.

**Done when:** `install.sh` on a clean Debian container gives you a login page at `https://bookshelf.lan`, and re-running it updates the app.

## Phase 1 – Manual catalog

**Goal:** books can be entered, browsed and searched by hand.

- Schema: books, authors, publishers, genres, age groups, and the join tables (SPEC §3).
- Build the genre seed: turn the Wikipedia list of writing genres into a hierarchical `seed/genres.yaml` (a one-time script; the result is reviewed and committed).
- Age group seed and admin pages to edit genres and age groups.
- Book form with author autocomplete, genre tree picker, cover upload and duplicate warning.
- List/grid views, detail page, filters (genre incl. sub-genres, age group, language, format, year), and full-text + trigram search.
- CSV/JSON export and import.
- Nightly `pg_dump` systemd timer.

**Done when:** 50 books can be entered on a phone, found again with typo-tolerant search, and filtered by genre and age.

## Phase 2 – ISBN & barcode

**Goal:** fast cataloging by scanning.

- ISBN utils: checksum validation, ISBN-10 ↔ 13 conversion, EAN-13 prefix check (978/979).
- Metadata providers behind one interface: Open Library, Google Books, DNB (SRU/MARC21). Queried in parallel, merged by field priority, and cached in `metadata_cache`.
- Map API subjects/categories → genre taxonomy (keyword mapping table, suggestions only).
- Live camera scanning page (zxing-js / `BarcodeDetector`), plus a photo-upload fallback decoded server-side with zxing-cpp.
- Rapid mode: scan → prefilled confirm card → save → camera reopens.
- Retry queue for lookups that failed while offline.

**Done when:** a shelf of 30 books with barcodes can be cataloged from a phone in under 10 minutes.

## Phase 3 – Image recognition (spine / cover / back)

**Goal:** catalog books without barcodes from photos, with a review queue.

1. **Upload & jobs:** multi-photo upload, the `scan_uploads` table, a Postgres-backed job queue, and the worker service. Images are downscaled and EXIF-rotated on upload.
2. **Barcode pass:** run zxing-cpp on every upload first; any hit goes straight into the Phase 2 lookup.
3. **Cover/back pass:** OCR the whole image → extract title/author candidates → search the APIs.
4. **Spine pass:** OpenCV segmentation (Canny + Hough vertical lines, splitting the shelf into strips) → per-strip OCR at 0/90/270° → text cleanup.
5. **Candidate search & scoring:** query Open Library/Google Books/DNB by title/author, optionally with web search (SearXNG) to find ISBNs. Score with rapidfuzz (title/author similarity) and cover pHash similarity. Thresholds: `matched` ≥ 0.85, `needs_review` 0.5–0.85, `no_match` < 0.5 (tuned on real photos).
6. **Review queue UI:** the crop next to the top 5 candidates; accept / pick another / search again / manual entry. Bulk "accept all high-confidence".
7. **Evaluation set:** 50–100 real photos of your own shelves with known answers, kept outside the repo. A script reports the precision/recall of the pipeline so threshold changes can be measured.
8. **Recognizer interface (SPEC R7a):** a common interface with Tesseract as the default implementation.
9. **Gemini fallback (SPEC §4.1):**
   - Gemini client using the official `google-genai` SDK, with a structured-output schema (title, authors, publisher, isbn, language, confidence).
   - Runs automatically for `needs_review` / `no_match` detections, plus an "Ask Gemini" button in the review queue.
   - Daily budget + per-minute throttle stored in Postgres; jobs wait for the next day on budget exhaustion or HTTP 429.
   - Settings page: on/off switch, key status, today's usage, privacy note.
   - Tests use recorded responses; no live API calls in CI.
   - Measure on the evaluation set: how many unsure detections Gemini turns into correct matches.

**Done when:** a photo of a full shelf produces one detection per spine, with most well-lit spines either matched or offering the right book among the top 5.

> Spine recognition is the riskiest part. Expect to iterate on segmentation and OCR quality using the evaluation set; the review queue is what keeps the results usable while it is imperfect.

## Phase 4 – Hardening

- Restore-from-backup script and a tested restore procedure.
- Image cleanup job (delete processed scan photos after N days).
- Performance check with 5,000 generated books.
- Update path: `install.sh` re-run (or `bookshelf-update`) with automatic pre-update DB backup.
- README: install, trusting the Caddy CA on iOS/Android, backup/restore.

## Later – Location (R8)

- `locations` table (room → shelf → position, self-referencing), a location filter, and "move books" bulk action.
- Possible link to spine scanning: a shelf photo also records where the books are.

---

## Suggested order & rough effort

| Phase | Effort (focused work) |
|---|---|
| 0 Foundations | 2–3 days |
| 1 Manual catalog | 4–6 days |
| 2 ISBN & barcode | 3–4 days |
| 3 Image recognition | 8–13 days (iterative, incl. Gemini fallback) |
| 4 Hardening | 2–3 days |

Phases 0–2 already give a fully useful app. Phase 3 can be refined over time.
